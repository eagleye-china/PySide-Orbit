# src/pyside_orbit/db/sqlalchemy_driver.py
# 数据层可选后端：SQLAlchemy 2.x（PostgreSQL / MySQL / 其它），懒导入。
"""``NovaSqlAlchemyDriver`` —— 让"换库只改 URL"真正成立的那一半。

## 为什么它不是默认

SQLite 用标准库就能跑得又快又好（见 ``driver.py`` 的四条理由），而绝大多数
桌面/工位/单机部署根本不会离开 SQLite。**默认路径不该为一个多数人用不到的
能力背上 3 个包的依赖**。装了 ``sqlalchemy`` 且 URL 不是 ``sqlite:`` 时，
本驱动自动接管 —— 上层零改动。

## 占位符口径

本库所有 SQL 用 ``?``（qmark）书写，因为它最直观且是 sqlite3 的原生风格。
PostgreSQL / MySQL 驱动用的是 ``%s``（format）风格，因此这里做一次**带词法
保护的**占位符转换：

* 跳过单引号字符串、双引号标识符、``--`` 与 ``/* */`` 注释里的 ``?``；
* ``??`` 转义为字面 ``?``；
* 驱动 paramstyle 不在 ``{qmark, format}`` 内时**直接报错**，不做静默猜测。

参数始终以元组按位置传递。psycopg2 / psycopg3 / mysqlclient / pymysql 都接受
这种组合；真正只支持 ``pyformat`` 的驱动属于少数派，明确拒绝比"猜坏了再查"好。
"""
from __future__ import annotations

import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any

from .config import NovaDatabaseConfig
from .driver import Row
from .errors import NovaDbConfigError, NovaDbIntegrityError, NovaDbOperationalError

_INSTALL_HINT = (
    "非 SQLite 数据库需要可选依赖：pip install \"pyside-orbit[db]\""
    "（或直接 pip install sqlalchemy) "
)


def convert_qmarks(sql: str, style: str) -> str:
    """把 ``?`` 占位符转成目标 paramstyle；词法安全（不碰字符串/标识符/注释）。"""
    if style == "qmark":
        return sql
    if style != "format":
        raise NovaDbConfigError(f"不支持的 DBAPI paramstyle：{style}（仅支持 qmark / format）")
    out: list[str] = []
    i, n = 0, len(sql)
    quote: str | None = None
    while i < n:
        ch = sql[i]
        if quote is not None:
            out.append(ch)
            if ch == quote:
                if i + 1 < n and sql[i + 1] == quote:   # '' / "" 转义
                    out.append(sql[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            out.append(ch)
            i += 1
            continue
        if sql.startswith("--", i):
            end = sql.find("\n", i)
            end = n if end < 0 else end
            out.append(sql[i:end])
            i = end
            continue
        if sql.startswith("/*", i):
            end = sql.find("*/", i)
            end = n if end < 0 else end + 2
            out.append(sql[i:end])
            i = end
            continue
        if ch == "?":
            if i + 1 < n and sql[i + 1] == "?":        # ?? 转义
                out.append("?")
                i += 2
                continue
            out.append("%s")
            i += 1
            continue
        out.append(ch)
        i += 1
    return "".join(out)


class NovaSqlAlchemyDriver:
    """SQLAlchemy 2.x 驱动（可选后端）。"""

    def __init__(self, config: NovaDatabaseConfig) -> None:
        try:
            from sqlalchemy import create_engine
        except ImportError as exc:  # pragma: no cover - 取决于宿主环境
            raise NovaDbConfigError(_INSTALL_HINT + f"（原始错误：{exc}）") from exc
        self._config = config
        kwargs: dict[str, Any] = {"echo": config.echo, "future": True, "pool_pre_ping": True}
        if not config.is_sqlite:
            kwargs.update(pool_size=config.pool_size, max_overflow=config.max_overflow)
        self._engine = create_engine(config.url, **kwargs)
        self._local = threading.local()
        self._closed = False

    # ── 连接与事务 ───────────────────────────────────────────────
    @property
    def dialect(self) -> str:  # type: ignore[override]
        return str(self._engine.dialect.name)

    @property
    def _conn(self):
        conn = getattr(self._local, "conn", None)
        if conn is None:
            if self._closed:
                raise NovaDbOperationalError("驱动已关闭，不能再取连接")
            conn = self._engine.connect()
            self._local.conn = conn
            self._local.tx = None
            self._local.sp = []
        return conn

    @property
    def in_transaction(self) -> bool:
        conn = getattr(self._local, "conn", None)
        return bool(conn is not None and getattr(self._local, "tx", None) is not None)

    def begin(self, write: bool = True) -> None:
        if self.in_transaction:
            raise NovaDbOperationalError("已有事务在进行中，嵌套请用 savepoint()")
        self._local.tx = self._conn.begin()

    def commit(self) -> None:
        tx = getattr(self._local, "tx", None)
        if tx is not None:
            tx.commit()
            self._local.tx = None

    def rollback(self) -> None:
        tx = getattr(self._local, "tx", None)
        if tx is not None:
            try:
                tx.rollback()
            finally:
                self._local.tx = None

    def savepoint(self, name: str) -> None:
        self._local.sp.append(self._conn.begin_nested())

    def release(self, name: str) -> None:
        if self._local.sp:
            self._local.sp.pop().commit()

    def rollback_to(self, name: str) -> None:
        if self._local.sp:
            self._local.sp.pop().rollback()

    # ── 语句 ─────────────────────────────────────────────────────
    @property
    def _style(self) -> str:
        return str(self._engine.dialect.paramstyle)

    def _exec(self, sql: str, params: Sequence[Any]):
        stmt = convert_qmarks(sql, self._style)
        try:
            return self._conn.exec_driver_sql(stmt, tuple(params))
        except Exception as exc:  # noqa: BLE001 - 统一映射为数据层异常族
            module = type(exc).__module__
            if "sqlalchemy.exc" in module and "Integrity" in type(exc).__name__:
                raise NovaDbIntegrityError(str(exc)) from exc
            raise NovaDbOperationalError(f"{exc} | SQL: {sql}") from exc

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        result = self._exec(sql, params)
        if result.returns_rows is False:
            return []
        keys = list(result.keys())
        return [dict(zip(keys, row, strict=False)) for row in result.fetchall()]

    def query_one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        return int(self._exec(sql, params).rowcount or 0)

    def executemany(self, sql: str, seq: Iterable[Sequence[Any]]) -> int:
        total = 0
        for params in seq:      # SQLAlchemy 2.x 无 DBAPI executemany 的稳定入口
            total += self.execute(sql, params)
        return total

    def insert(self, sql: str, params: Sequence[Any] = ()) -> int:
        result = self._exec(sql, params)
        try:
            return int(result.inserted_primary_key[0] or 0)
        except (AttributeError, IndexError):  # pragma: no cover - 非自增表
            return int(result.rowcount or 0)

    # ── 生命周期 ─────────────────────────────────────────────────
    def release_thread_connection(self) -> None:
        conn = getattr(self._local, "conn", None)
        if conn is not None:
            try:
                if getattr(self._local, "tx", None) is not None:
                    self.rollback()
                conn.close()
            finally:
                self._local.conn = None
                self._local.sp = []

    def close(self) -> None:
        self._closed = True
        self.release_thread_connection()
        self._engine.dispose()

    def stats(self) -> dict[str, Any]:
        try:
            pool_status = str(self._engine.pool.status())
        except Exception:  # noqa: BLE001 - 非池化引擎
            pool_status = "n/a"
        return {"dialect": self.dialect, "target": self._config.describe(),
                "pool": pool_status, "inTransaction": self.in_transaction}

    @contextmanager
    def transaction(self, write: bool = True) -> Iterator[None]:
        self.begin(write)
        try:
            yield
        except BaseException:
            self.rollback()
            raise
        else:
            self.commit()
