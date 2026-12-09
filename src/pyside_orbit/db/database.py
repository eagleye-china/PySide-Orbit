# src/pyside_orbit/db/database.py
# 数据层第 3 件：数据库门面 + 事务单元（UnitOfWork）。
"""``NovaDatabase`` 与 ``NovaUnitOfWork``。

分层职责：本模块是"连接与事务"的唯一持有者。``repositories/`` 拿它开事务，
``bridge/`` 拿它交给工作线程，``models/`` 完全不认识它。

三个刻意设计：

**1）事务边界在仓储层，不在 UI 事件里。**
``uow`` 是上下文管理器：进入开事务、正常退出提交、异常回滚。桥接层的每个 Slot
都只负责"起一个 uow 并把工作交出去"，不存在"改了一半已落库"的中间态。

**2）自动事务只兜底，不替代 uow。**
``db.execute(...)`` 在没有活动事务时会自建一个短事务；如果调用方已开着 uow，
它**并入外层**而不是再开一个 —— 这正是"批量提交"能生效的前提。

**3）提交后回调（after_commit）是模型刷新的安全点。**
UI 只能在数据真正落库后把"未提交"标记清掉。回调在 commit 成功之后执行，
顺序稳定；回调内抛异常只记录不中断（一次刷新失败不该让整笔提交看起来失败）。
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from .config import NovaDatabaseConfig
from .driver import NovaDriver, NovaSqliteDriver, Row, quote_ident
from .errors import NovaDbError, NovaDbOperationalError

log = logging.getLogger("pyside_orbit.db")

CommitHook = Callable[[], None]


class NovaUnitOfWork:
    """一个事务单元。

    用法::

        with db.unit_of_work() as uow:
            uow.execute("INSERT INTO t(a) VALUES (?)", (1,))
            uow.after_commit(model.reload)     # 落库成功后才执行

    嵌套::

        with db.unit_of_work() as outer:
            with outer.savepoint("inner"):
                ...          # 内层失败只回滚到 savepoint，外层可继续
    """

    def __init__(self, database: NovaDatabase, write: bool = True,
                 *, name: str = "uow") -> None:
        self.database = database
        self.write = write
        self.name = name
        self._nested = False
        self._savepoint: str | None = None
        self._done = False
        self._commit_hooks: list[CommitHook] = []
        self._rollback_hooks: list[CommitHook] = []

    # ── 上下文管理 ───────────────────────────────────────────────
    def __enter__(self) -> NovaUnitOfWork:
        driver = self.database.driver
        self._nested = driver.in_transaction
        if self._nested:
            self._savepoint = self.database.next_savepoint_name()
            driver.savepoint(self._savepoint)
        else:
            driver.begin(self.write)
        return self

    def __exit__(self, exc_type, exc, tb) -> bool:
        driver = self.database.driver
        self._done = True
        if self._nested and self._savepoint:
            try:
                if exc_type is None:
                    driver.release(self._savepoint)
                    self._run_hooks(self._commit_hooks, "after_commit")
                else:
                    driver.rollback_to(self._savepoint)
                    driver.release(self._savepoint)
                    self._run_hooks(self._rollback_hooks, "after_rollback")
            except NovaDbError:
                if exc_type is None:
                    raise
                log.warning("savepoint 收尾失败（已被外层异常覆盖）", exc_info=True)
            return False
        if exc_type is None:
            try:
                driver.commit()
            except BaseException:
                driver.rollback()
                self._run_hooks(self._rollback_hooks, "after_rollback")
                raise
            self._run_hooks(self._commit_hooks, "after_commit")
        else:
            driver.rollback()
            self._run_hooks(self._rollback_hooks, "after_rollback")
        return False

    # 允许 `with db.unit_of_work() as uow:` 之外写成 `with db.transaction() as uow:`
    def __repr__(self) -> str:  # pragma: no cover - 调试辅助
        state = "done" if self._done else ("nested" if self._nested else "open")
        return f"<NovaUnitOfWork {self.name} write={self.write} {state}>"

    # ── 语句 ─────────────────────────────────────────────────────
    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        return self.database.driver.query(sql, params)

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        rows = self.database.driver.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        return self.database.driver.execute(sql, params)

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> int:
        return self.database.driver.executemany(sql, seq)

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        return self.database.driver.insert(sql, params)

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        """取单行单列（``COUNT(*)`` 等），无结果返回 ``default``。"""
        row = self.query_one(sql, params)
        if not row:
            return default
        return next(iter(row.values()))

    @contextmanager
    def savepoint(self, name: str | None = None) -> Iterator[NovaUnitOfWork]:
        """子事务：内层失败只回滚到此处，外层仍可继续（或主动放弃）。"""
        label = name or self.database.next_savepoint_name()
        driver = self.database.driver
        child = NovaUnitOfWork(self.database, self.write, name=label)
        driver.savepoint(label)
        child._nested = True
        child._savepoint = label
        try:
            yield child
        except BaseException:
            driver.rollback_to(label)
            driver.release(label)
            child._run_hooks(child._rollback_hooks, "after_rollback")
            raise
        else:
            driver.release(label)
            child._run_hooks(child._commit_hooks, "after_commit")
        finally:
            child._done = True

    # ── 回调 ─────────────────────────────────────────────────────
    def after_commit(self, fn: CommitHook) -> None:
        self._commit_hooks.append(fn)

    def after_rollback(self, fn: CommitHook) -> None:
        self._rollback_hooks.append(fn)

    @staticmethod
    def _run_hooks(hooks: list[CommitHook], kind: str) -> None:
        for hook in hooks:
            try:
                hook()
            except Exception:  # noqa: BLE001 - 刷新回调失败不得吞掉已成功的提交
                log.exception("%s 回调失败", kind)


class NovaDatabase:
    """数据库门面：持有一个驱动，提供事务单元与便捷语句入口。

    ::

        db = NovaDatabase.sqlite("data/app.db")
        db.migrate(MIGRATIONS)               # 启动即迁移（幂等）
        with db.unit_of_work() as uow:
            uow.execute("INSERT INTO task(title) VALUES (?)", ("写方案",))
    """

    def __init__(self, config: NovaDatabaseConfig | str | None = None, *,
                 driver: NovaDriver | None = None) -> None:
        if isinstance(config, str):
            config = NovaDatabaseConfig(url=config)
        self._config = config or NovaDatabaseConfig()
        self._driver: NovaDriver = driver or self._build_driver(self._config)
        self._sp = 0
        self._closed = False

    @staticmethod
    def _build_driver(config: NovaDatabaseConfig) -> NovaDriver:
        kind = config.resolved_driver
        if kind == "sqlalchemy":
            from .sqlalchemy_driver import NovaSqlAlchemyDriver

            return NovaSqlAlchemyDriver(config)
        return NovaSqliteDriver(config)

    # ── 工厂 ─────────────────────────────────────────────────────
    @classmethod
    def sqlite(cls, path: str = "orbit.db", **kwargs: Any) -> NovaDatabase:
        return cls(NovaDatabaseConfig.sqlite(path, **kwargs))

    @classmethod
    def memory(cls, name: str = "shared", **kwargs: Any) -> NovaDatabase:
        return cls(NovaDatabaseConfig.memory(name, **kwargs))

    @classmethod
    def from_url(cls, url: str, **kwargs: Any) -> NovaDatabase:
        return cls(NovaDatabaseConfig(url=url, **kwargs))

    # ── 属性 ─────────────────────────────────────────────────────
    @property
    def config(self) -> NovaDatabaseConfig:
        return self._config

    @property
    def driver(self) -> NovaDriver:
        if self._closed:
            raise NovaDbOperationalError("数据库已关闭")
        return self._driver

    @property
    def dialect(self) -> str:
        return self._driver.dialect

    def quote(self, name: str) -> str:
        return quote_ident(name, self.dialect)

    # ── 事务 ─────────────────────────────────────────────────────
    def unit_of_work(self, write: bool = True, *, name: str = "uow") -> NovaUnitOfWork:
        return NovaUnitOfWork(self, write, name=name)

    def read(self) -> NovaUnitOfWork:
        """只读事务：不开写锁，WAL 下与写并发不互斥。"""
        return NovaUnitOfWork(self, False, name="read")

    transaction = unit_of_work

    def next_savepoint_name(self) -> str:
        self._sp += 1
        return f"sp_{self._sp}"

    # ── 自动事务的便捷语句（无活动事务时自建短事务） ─────────────
    @contextmanager
    def _auto(self, write: bool = True) -> Iterator[None]:
        if self._driver.in_transaction:
            yield
            return
        self._driver.begin(write)
        try:
            yield
        except BaseException:
            self._driver.rollback()
            raise
        else:
            self._driver.commit()

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._auto():
            return self._driver.execute(sql, params)

    def executemany(self, sql: str, seq: Sequence[Sequence[Any]]) -> int:
        with self._auto():
            return self._driver.executemany(sql, seq)

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        with self._auto():
            return self._driver.insert(sql, params)

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        return self._driver.query(sql, params)

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        rows = self._driver.query(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql: str, params: Sequence[Any] = (), default: Any = None) -> Any:
        row = self.query_one(sql, params)
        return next(iter(row.values())) if row else default

    def table_exists(self, table: str) -> bool:
        sql = ("SELECT name FROM sqlite_master WHERE type='table' AND name=?"
               if self.dialect == "sqlite" else
               "SELECT table_name FROM information_schema.tables WHERE table_name=?")
        return self.query_one(sql, (table,)) is not None

    def columns_of(self, table: str) -> list[str]:
        """表当前列名（迁移里的幂等加列判断用）。"""
        if self.dialect == "sqlite":
            return [r["name"] for r in self.query(f"PRAGMA table_info({self.quote(table)})")]
        rows = self.query(
            "SELECT column_name FROM information_schema.columns WHERE table_name=?",
            (table,),
        )
        return [str(r["column_name"]) for r in rows]

    # ── 迁移 ─────────────────────────────────────────────────────
    def migrate(self, migrations: Sequence[Any], target: int | None = None) -> list[int]:
        """把库推进到目标版本（默认最新）；返回本次实际应用的版本列表。"""
        from .migrations import NovaMigrator

        return NovaMigrator(self, migrations).upgrade(target)

    def schema_version(self) -> int:
        from .migrations import NovaMigrator

        return NovaMigrator(self, ()).current()

    # ── 运维 ─────────────────────────────────────────────────────
    def checkpoint(self) -> None:
        """WAL 落盘检查点；进程优雅退出前调用可缩小 ``-wal`` 残留。"""
        if self.dialect == "sqlite":
            # 内存库无 WAL，PRAGMA 会失败；检查点失败不影响收尾。
            with contextlib.suppress(NovaDbError):
                self.driver.query("PRAGMA wal_checkpoint(TRUNCATE)")

    def stats(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "url": self._config.describe(),
            "dialect": self.dialect,
            "closed": self._closed,
        }
        hook = getattr(self._driver, "stats", None)
        if callable(hook):
            data.update(hook())
        return data

    def release_thread_connection(self) -> None:
        self._driver.release_thread_connection()

    def close(self) -> None:
        if not self._closed:
            try:
                self._driver.commit()
            except NovaDbError:  # pragma: no cover
                self._driver.rollback()
            self._driver.close()
            self._closed = True

    def __enter__(self) -> NovaDatabase:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
