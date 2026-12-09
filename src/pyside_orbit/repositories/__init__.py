# src/pyside_orbit/repositories/__init__.py
"""``pyside_orbit.repositories`` —— 企业级旗舰栈 · 第 2 层：仓储层。

**唯一写 SQL 的包。** 上层拿到的永远是 ``dict`` 行、``NovaPage``、``NovaDeltaResult``，
不拿驱动、不拿连接、不拿游标。

::

    from pyside_orbit.repositories import NovaRepository, NovaAuditRepository

    audit = NovaAuditRepository(db).ensure()
    tasks = NovaRepository(db, "task", primary_key="id",
                           columns=("title", "done", "prio"),
                           audit=audit, default_order="id DESC")

    page = tasks.page(offset=0, limit=100)          # 分页 + 总数
    tasks.apply_delta(delta.to_payload(), actor="zhang")

模块分工：

===========  ==========================================================
``base``     表级 CRUD / 分页 / 字段级批量提交（CachedUpdates 的落点）
``audit``    append-only 审计台账（与业务事务同边界）
===========  ==========================================================

依赖方向：``..db`` ← 本包 ← ``models/bridge``。本包**不许** import ``models`` / ``bridge``
/ ``workers``（由 ``tests/test_enterprise_layering.py`` 守）。
"""
from .audit import AUDIT_DDL, AUDIT_TABLE, NovaAuditEntry, NovaAuditRepository
from .base import KEY_FIELD, NovaDeltaResult, NovaPage, NovaRepository

__all__ = [
    "AUDIT_DDL",
    "AUDIT_TABLE",
    "KEY_FIELD",
    "NovaAuditEntry",
    "NovaAuditRepository",
    "NovaDeltaResult",
    "NovaPage",
    "NovaRepository",
]
