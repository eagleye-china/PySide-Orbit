# src/pyside_orbit/db/__init__.py
"""``pyside_orbit.db`` —— 企业级旗舰栈 · 第 1 层：数据层。

**唯一知道"数据库在哪"的包。** 上层（repositories / models / workers / bridge）
一律通过 ``NovaDatabase`` 交互，没有任何一处再出现连接串。

::

    from pyside_orbit.db import NovaDatabase, NovaDatabaseConfig, NovaMigration

    db = NovaDatabase.sqlite("data/app.db")     # 或 NovaDatabase.from_url(os.environ[...])
    db.migrate([
        NovaMigration(1, "建任务表", statements=["CREATE TABLE task (...)"]),
    ])

模块分工：

=================  ==========================================================
``config``         连接口径（URL / PRAGMA / 池）—— 换库只改这里
``driver``         驱动协议 + 标准库 SQLite 实现（零依赖，默认后端）
``sqlalchemy_driver`` 可选后端（PostgreSQL / MySQL），URL 一改即接管
``database``       门面 + 事务单元（UnitOfWork）
``migrations``     版本化迁移（零依赖，替代 Alembic 的常用 20%）
``pending``        未提交改动的持久化（本地优先草稿）
``errors``         异常族
=================  ==========================================================

依赖方向：``config/errors`` ← ``driver`` ← ``database`` ← ``migrations/pending``。
反向 import 由 ``tests/test_enterprise_layering.py`` 守着。
"""
from .config import NovaDatabaseConfig
from .database import NovaDatabase, NovaUnitOfWork
from .driver import NovaDriver, NovaSqliteDriver, Row, quote_ident
from .errors import (
    NovaDbConfigError,
    NovaDbError,
    NovaDbIntegrityError,
    NovaDbOperationalError,
    NovaMigrationError,
)
from .migrations import (
    VERSION_TABLE,
    NovaMigration,
    NovaMigrator,
    ensure_column,
    ensure_index,
    rebuild_table,
)
from .pending import PENDING_TABLE, NovaPendingDraft, NovaPendingStore

__all__ = [
    "PENDING_TABLE",
    "VERSION_TABLE",
    "NovaDatabase",
    "NovaDatabaseConfig",
    "NovaDbConfigError",
    "NovaDbError",
    "NovaDbIntegrityError",
    "NovaDbOperationalError",
    "NovaDriver",
    "NovaMigration",
    "NovaMigrationError",
    "NovaMigrator",
    "NovaPendingDraft",
    "NovaPendingStore",
    "NovaSqliteDriver",
    "NovaUnitOfWork",
    "Row",
    "ensure_column",
    "ensure_index",
    "quote_ident",
    "rebuild_table",
]
