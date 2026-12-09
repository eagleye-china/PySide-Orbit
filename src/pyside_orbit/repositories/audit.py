# src/pyside_orbit/repositories/audit.py
# 仓储层：append-only 审计台账。
"""``NovaAuditRepository`` —— 谁、何时、对哪张表哪条记录做了什么。

## 为什么审计要长在仓储层

审计的实现方式有三种，代价差一个数量级：

1. **数据库触发器**：性能最好，但只记得出 ``OLD/NEW``，记不出"谁"（操作者不在
   SQL 上下文里），也写不进业务动作名。
2. **ORM 事件钩子**：能拿到对象，但只在用 ORM 的路径生效；本库的仓储直接写 SQL，
   钩子覆盖不到，反而会造成"有些改动没审计"的假安心。
3. **仓储统一入口**（本实现）：所有写操作本来就必须经过 ``NovaRepository``，
   在这里记是**唯一全覆盖**的位置，且天然与业务事务同一提交边界 —— 改动落库
   则审计落库，改动回滚则审计也回滚。**审计不会记录"没发生的事"**。

## 只记变化字段

``before`` / ``after`` 都只装**本次真正被改的列**（新增行装全量，删除行只装主键
命中的那一行）。整行快照会让日志表在一年内膨胀到主业务表的数倍，而排查时 99%
的信息量集中在差异上。

## 为什么 append-only

不提供 update / delete 方法，也不给"清空审计"的入口。审计表的生命周期由 DBA
的归档策略管，不由应用代码管 —— 一个能被应用删掉的审计等于没有审计。
"""
from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from ..db import NovaDatabase, NovaUnitOfWork

AUDIT_TABLE = "orbit_audit_log"

AUDIT_DDL = f"""
CREATE TABLE IF NOT EXISTS {AUDIT_TABLE} (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    actor       TEXT    NOT NULL DEFAULT '',
    action      TEXT    NOT NULL,
    table_name  TEXT    NOT NULL,
    record_id   TEXT    NOT NULL DEFAULT '',
    before_json TEXT,
    after_json  TEXT
)
"""

AUDIT_INDEXES = (
    f"CREATE INDEX IF NOT EXISTS ix_audit_record ON {AUDIT_TABLE} (table_name, record_id)",
    f"CREATE INDEX IF NOT EXISTS ix_audit_ts ON {AUDIT_TABLE} (ts)",
)


@dataclass(frozen=True)
class NovaAuditEntry:
    """一条审计记录（读回来时已反序列化）。"""

    id: int
    ts: str
    actor: str
    action: str
    table: str
    record_id: str
    before: dict[str, Any] | None
    after: dict[str, Any] | None

    def diff(self) -> dict[str, tuple[Any, Any]]:
        """``{列: (旧值, 新值)}`` —— 只列真正变化的列，直接可喂给界面。"""
        before = self.before or {}
        after = self.after or {}
        keys = set(before) | set(after)
        return {k: (before.get(k), after.get(k)) for k in sorted(keys)
                if before.get(k) != after.get(k)}


class NovaAuditRepository:
    """审计台账读写。

    ::

        audit = NovaAuditRepository(db).ensure()
        repo = NovaRepository(db, "task", columns=("title", "done"), audit=audit)
        # 之后所有 apply_delta / update / insert 都自动记审计
        for e in audit.tail(20):
            print(e.ts, e.actor, e.action, e.table, e.record_id, e.diff())
    """

    def __init__(self, database: NovaDatabase, table: str = AUDIT_TABLE) -> None:
        self.db = database
        self.table = table
        self._ready = False

    def ensure(self) -> NovaAuditRepository:
        """建表 + 建索引（幂等）。"""
        if not self._ready:
            ddl = AUDIT_DDL if self.table == AUDIT_TABLE else AUDIT_DDL.replace(
                AUDIT_TABLE, self.table)
            self.db.execute(ddl)
            if self.table == AUDIT_TABLE:
                # 非 SQLite 后端的索引语法可能不同；建索引失败不该让审计整体不可用。
                for sql in AUDIT_INDEXES:
                    with contextlib.suppress(Exception):
                        self.db.execute(sql)
            self._ready = True
        return self

    def log(self, action: str, table: str, record_id: Any, *,
            before: dict[str, Any] | None = None, after: dict[str, Any] | None = None,
            actor: str = "", uow: NovaUnitOfWork | None = None) -> None:
        """写一条审计。传 ``uow`` 时并入调用方事务（推荐）。"""
        self.ensure()
        sql = (f"INSERT INTO {self.table}(ts, actor, action, table_name, record_id,"
               " before_json, after_json) VALUES (?, ?, ?, ?, ?, ?, ?)")
        args = (_now(), actor or "", action, table, str(record_id) if record_id is not None else "",
                _dump(before), _dump(after))
        if uow is not None:
            uow.execute(sql, args)
        else:
            self.db.execute(sql, args)

    # ── 读 ───────────────────────────────────────────────────────
    def tail(self, limit: int = 50, *, actor: str = "", table: str = "") -> list[NovaAuditEntry]:
        where, args = [], []
        if actor:
            where.append("actor=?")
            args.append(actor)
        if table:
            where.append("table_name=?")
            args.append(table)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        rows = self.db.query(
            f"SELECT * FROM {self.table}{clause} ORDER BY id DESC LIMIT ?",
            (*args, int(limit)),
        )
        return [self._entry(r) for r in rows]

    def for_record(self, table: str, record_id: Any, limit: int = 50) -> list[NovaAuditEntry]:
        rows = self.db.query(
            f"SELECT * FROM {self.table} WHERE table_name=? AND record_id=?"
            " ORDER BY id DESC LIMIT ?",
            (table, str(record_id), int(limit)),
        )
        return [self._entry(r) for r in rows]

    def count(self, *, table: str = "", action: str = "") -> int:
        where, args = [], []
        if table:
            where.append("table_name=?")
            args.append(table)
        if action:
            where.append("action=?")
            args.append(action)
        clause = f" WHERE {' AND '.join(where)}" if where else ""
        return int(self.db.scalar(f"SELECT COUNT(*) FROM {self.table}{clause}", tuple(args),
                                  default=0) or 0)

    @staticmethod
    def _entry(row: dict[str, Any]) -> NovaAuditEntry:
        return NovaAuditEntry(
            id=int(row.get("id") or 0),
            ts=str(row.get("ts") or ""),
            actor=str(row.get("actor") or ""),
            action=str(row.get("action") or ""),
            table=str(row.get("table_name") or ""),
            record_id=str(row.get("record_id") or ""),
            before=_load(row.get("before_json")),
            after=_load(row.get("after_json")),
        )


def _dump(value: dict[str, Any] | None) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)


def _load(value: Any) -> dict[str, Any] | None:
    if not value:
        return None
    try:
        data = json.loads(value)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
