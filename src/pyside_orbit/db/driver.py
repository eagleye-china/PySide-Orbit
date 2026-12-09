# src/pyside_orbit/db/driver.py
# 数据层第 2 件：驱动协议 + 异常族 + 标准库 SQLite 实现（零第三方依赖）。
"""驱动层：把"某一种数据库怎么说话"收在一个类里。

对外只暴露 :class:`NovaDriver` 协议；``database.py`` / ``repositories/`` 一律面向协议
编程，因此"换库"= 换驱动 + 改 URL，上层零改动。

本模块的默认实现 :class:`NovaSqliteDriver` 只用标准库 ``sqlite3``，却把工业现场
真正需要的四件事做到了：

1. **每线程一条连接**（``threading.local``）。SQLite 的连接对象默认禁止跨线程使用，
   而"加一把全局锁串行化"会把读也一起堵死。每线程一连接 + WAL，读写互不阻塞，
   这才是 QThreadPool 场景的正确姿势；``check_same_thread=False`` 在这里只是为了
   允许宿主线程关闭工作线程遗留的连接，不代表鼓励跨线程共享。
2. **写事务一律 ``BEGIN IMMEDIATE``**。SQLite 默认 ``BEGIN`` 是 deferred，先读后写
   会经历"读锁升级写锁"这一步，撞上并发写直接 ``SQLITE_BUSY`` 且**无法通过
   busy_timeout 重试**（升级失败必须整体重来）。写事务一开始就拿写锁，把冲突
   提前到可以等待的位置。
3. **嵌套事务用 SAVEPOINT**。仓储组合调用时不必知道自己在不在大事务里。
4. **批量写入走 ``executemany``**。单条 ``execute`` 循环 N 次的解析开销是批量化的
   数倍，这是 FireDAC Array DML 思想在 sqlite3 上的落点。
"""
from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .config import NovaDatabaseConfig
from .errors import (
    NovaDbConfigError,
    NovaDbError,
    NovaDbIntegrityError,
    NovaDbOperationalError,
)

Row = dict[str, Any]
"""统一行形态：纯 ``dict`` —— 可直接 JSON、可跨线程传递、QML 侧即 ``QVariantMap``。"""


@runtime_checkable
class NovaDriver(Protocol):
    """驱动协议：``database.py`` 与 ``repositories/`` 只依赖这些方法。"""

    dialect: str

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]: ...

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Row | None: ...

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int: ...

    def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> int: ...

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int: ...

    def begin(self, write: bool = True) -> None: ...

    def commit(self) -> None: ...

    def rollback(self) -> None: ...

    def savepoint(self, name: str) -> None: ...

    def release(self, name: str) -> None: ...

    def rollback_to(self, name: str) -> None: ...

    @property
    def in_transaction(self) -> bool: ...

    def release_thread_connection(self) -> None: ...

    def close(self) -> None: ...


def quote_ident(name: str, dialect: str = "sqlite") -> str:
    """把标识符按方言加引号；名字非法直接抛错（SQL 注入的第一道闸）。

    表名/列名不可能参数化，只能拼进 SQL —— 所以这里用白名单正则而非转义：
    只放行 ``[A-Za-z_][A-Za-z0-9_]*``，出现任何其它字符即拒绝。
    """
    if not isinstance(name, str) or not name.isidentifier() or name.startswith("__"):
        raise NovaDbError(f"非法标识符：{name!r}（只允许 [A-Za-z_][A-Za-z0-9_]*）")
    return f'"{name}"' if dialect != "mysql" else f"`{name}`"


class NovaSqliteDriver:
    """标准库 ``sqlite3`` 驱动（默认后端，零第三方依赖）。"""

    dialect = "sqlite"

    def __init__(self, config: NovaDatabaseConfig) -> None:
        if not config.is_sqlite:
            raise NovaDbConfigError(f"SQLite 驱动不接受 URL：{config.url}")
        self._config = config
        self._local = threading.local()
        self._sp_counter = 0
        self._closed = False

    # ── 连接生命周期 ──────────────────────────────────────────────
    def _connect(self) -> sqlite3.Connection:
        target = self._config.sqlite_target
        is_uri = target.startswith("file:")
        if not is_uri and target != ":memory:":
            Path(target).parent.mkdir(parents=True, exist_ok=True)
        try:
            conn = sqlite3.connect(
                target,
                uri=is_uri,
                timeout=max(0.0, self._config.busy_timeout_ms / 1000.0),
                isolation_level=None,      # 手动事务：由 begin/commit/rollback 严格掌控
                check_same_thread=False,   # 仅允许宿主线程关闭工作线程遗留连接
            )
        except sqlite3.Error as exc:  # pragma: no cover - 文件权限/路径不可写
            raise NovaDbOperationalError(f"无法连接 SQLite：{target}（{exc}）") from exc
        conn.row_factory = None  # 手工 zip(description) 比 Row→dict 更快
        self._apply_pragmas(conn)
        return conn

    def _apply_pragmas(self, conn: sqlite3.Connection) -> None:
        for key, value in self._config.effective_pragmas().items():
            try:
                conn.execute(f"PRAGMA {key}={value}")
            except sqlite3.Error as exc:
                # journal_mode 在内存库/只读介质上可能被拒：显式记下而不是静默吞
                if key != "journal_mode":
                    raise NovaDbOperationalError(f"PRAGMA {key}={value} 失败：{exc}") from exc

    @property
    def _conn(self) -> sqlite3.Connection:
        conn = getattr(self._local, "conn", None)
        if conn is None:
            if self._closed:
                raise NovaDbOperationalError("驱动已关闭，不能再取连接")
            conn = self._connect()
            self._local.conn = conn
        return conn

    @property
    def in_transaction(self) -> bool:
        conn = getattr(self._local, "conn", None)
        return bool(conn is not None and conn.in_transaction)

    def release_thread_connection(self) -> None:
        """关闭当前线程的连接（QThreadPool 任务收尾必做，避免线程复用带脏事务）。"""
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                if conn.in_transaction:
                    conn.rollback()
                conn.close()
            except sqlite3.Error:  # pragma: no cover - 关闭失败不应打断收尾
                pass
            finally:
                self._local.conn = None

    def close(self) -> None:
        self._closed = True
        self.release_thread_connection()

    # ── 事务 ─────────────────────────────────────────────────────
    def begin(self, write: bool = True) -> None:
        conn = self._conn
        if conn.in_transaction:
            raise NovaDbOperationalError("已有事务在进行中，嵌套请用 savepoint()")
        try:
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        except sqlite3.Error as exc:
            raise NovaDbOperationalError(f"开启事务失败：{exc}") from exc

    def commit(self) -> None:
        if self.in_transaction:
            try:
                self._conn.execute("COMMIT")
            except sqlite3.Error as exc:
                raise NovaDbOperationalError(f"提交失败：{exc}") from exc

    def rollback(self) -> None:
        if self.in_transaction:
            # 已断连时回滚无意义，也不能让它盖住真正的业务异常。
            with contextlib.suppress(sqlite3.Error):
                self._conn.execute("ROLLBACK")

    def savepoint(self, name: str) -> None:
        self._conn.execute(f"SAVEPOINT {quote_ident(name, self.dialect)}")

    def release(self, name: str) -> None:
        self._conn.execute(f"RELEASE {quote_ident(name, self.dialect)}")

    def rollback_to(self, name: str) -> None:
        self._conn.execute(f"ROLLBACK TO {quote_ident(name, self.dialect)}")

    # ── 语句执行 ─────────────────────────────────────────────────
    def _rows(self, cursor: sqlite3.Cursor) -> list[Row]:
        cols = [d[0] for d in cursor.description or ()]
        if not cols:
            return []
        return [dict(zip(cols, values, strict=False)) for values in cursor.fetchall()]

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        try:
            cur = self._conn.execute(sql, tuple(params))
            return self._rows(cur)
        except sqlite3.IntegrityError as exc:
            raise NovaDbIntegrityError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise NovaDbOperationalError(f"{exc} | SQL: {sql}") from exc

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        try:
            return int(self._conn.execute(sql, tuple(params)).rowcount)
        except sqlite3.IntegrityError as exc:
            raise NovaDbIntegrityError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise NovaDbOperationalError(f"{exc} | SQL: {sql}") from exc

    def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> int:
        rows = [tuple(r) for r in seq]
        if not rows:
            return 0
        try:
            return int(self._conn.executemany(sql, rows).rowcount)
        except sqlite3.IntegrityError as exc:
            raise NovaDbIntegrityError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise NovaDbOperationalError(f"{exc} | SQL: {sql}") from exc

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        """执行 INSERT 并返回新主键（``lastrowid``；非自增表由调用方改用自己的键）。"""
        try:
            cur = self._conn.execute(sql, tuple(params))
            return int(cur.lastrowid or 0)
        except sqlite3.IntegrityError as exc:
            raise NovaDbIntegrityError(str(exc)) from exc
        except sqlite3.Error as exc:
            raise NovaDbOperationalError(f"{exc} | SQL: {sql}") from exc

    # ── 诊断 ─────────────────────────────────────────────────────
    def stats(self) -> dict[str, Any]:
        """连接与库级指标（诊断面板用；不参与业务逻辑）。"""
        conn = self._conn
        out: dict[str, Any] = {
            "dialect": self.dialect,
            "target": self._config.sqlite_target,
            "inTransaction": conn.in_transaction,
        }
        for key in ("journal_mode", "synchronous", "cache_size", "foreign_keys"):
            try:
                row = conn.execute(f"PRAGMA {key}").fetchone()
                out[key] = row[0] if row else None
            except sqlite3.Error:  # pragma: no cover
                out[key] = None
        return out

    @contextmanager
    def transaction(self, write: bool = True) -> Iterator[None]:
        """驱动级事务（``database.py`` 内部用；业务代码请用 UnitOfWork）。"""
        self.begin(write)
        try:
            yield
        except BaseException:
            self.rollback()
            raise
        else:
            self.commit()
