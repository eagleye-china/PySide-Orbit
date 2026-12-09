# src/pyside_orbit/db/pending.py
# 数据层第 5 件：未提交改动的持久化（本地优先 / 断电不丢草稿）。
"""``NovaPendingStore`` —— 把 Delta 落成一张表，关掉应用再打开草稿还在。

FireDAC 的 "Offline 公文包" 在桌面世界的真实价值不是"断网合并"，而是
**"我改了 20 行，老板叫我去开会，回来电脑被强制重启"**。内存里的 Delta
活不过这一刻，所以旗舰栈给 Delta 一个可选的持久化落点。

它刻意做得很薄：

* 一张表：``scope``（业务分区，如 ``taskboard``）+ ``payload``（JSON）+ ``revision``；
* 一把覆盖写：同一 scope 只留最新一份草稿，不做版本历史（历史属于审计表）；
* **不自动保存**。什么时候存是业务决定（定时 / 失焦 / 退出前），组件库不替
  宿主猜 —— 猜错会变成"我明明撤销了，怎么又回来了"。

与 ``repositories/audit.py`` 的分工：这张表记"还没发生的事"，审计表记"已经发生
的事"。两者都不该被业务代码随便改，因此只暴露 save / load / drop。
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from .database import NovaDatabase

PENDING_TABLE = "orbit_pending_changes"

PENDING_DDL = f"""
CREATE TABLE IF NOT EXISTS {PENDING_TABLE} (
    scope      TEXT PRIMARY KEY,
    payload    TEXT NOT NULL,
    revision   INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
)
"""


@dataclass(frozen=True)
class NovaPendingDraft:
    """读回来的草稿。"""

    scope: str
    payload: dict[str, Any]
    revision: int
    updated_at: str

    @property
    def is_empty(self) -> bool:
        return not any(self.payload.get(k) for k in ("created", "updated", "deleted"))


class NovaPendingStore:
    """未提交改动的持久化仓库。"""

    def __init__(self, database: NovaDatabase, table: str = PENDING_TABLE) -> None:
        self.db = database
        self.table = table
        self._ready = False

    def ensure(self) -> None:
        if not self._ready:
            self.db.execute(PENDING_DDL if self.table == PENDING_TABLE else
                            PENDING_DDL.replace(PENDING_TABLE, self.table))
            self._ready = True

    def save(self, scope: str, payload: dict[str, Any], *, revision: int = 1) -> None:
        """覆盖写同一 scope 的草稿（先 ensure，调用方不必关心建表）。"""
        self.ensure()
        upsert = self.db.dialect in ("sqlite", "postgresql")
        if upsert:
            sql = (
                f"INSERT INTO {self.table}(scope, payload, revision, updated_at)"
                " VALUES (?, ?, ?, ?) ON CONFLICT(scope) DO UPDATE SET"
                " payload=excluded.payload, revision=excluded.revision,"
                " updated_at=excluded.updated_at"
            )
        else:  # MySQL 语义：REPLACE 即"删旧插新"
            sql = (f"REPLACE INTO {self.table}(scope, payload, revision, updated_at)"
                   " VALUES (?, ?, ?, ?)")
        self.db.execute(
            sql, (scope, json.dumps(payload, ensure_ascii=False), int(revision), _now())
        )

    def load(self, scope: str) -> NovaPendingDraft | None:
        self.ensure()
        row = self.db.query_one(
            f"SELECT scope, payload, revision, updated_at FROM {self.table} WHERE scope=?",
            (scope,),
        )
        if not row:
            return None
        try:
            payload = json.loads(row["payload"])
        except (TypeError, ValueError):     # 草稿损坏：读回 None 而不是让应用起不来
            return None
        return NovaPendingDraft(
            scope=str(row["scope"]), payload=payload if isinstance(payload, dict) else {},
            revision=int(row["revision"] or 1), updated_at=str(row["updated_at"] or ""),
        )

    def drop(self, scope: str) -> bool:
        self.ensure()
        return self.db.execute(f"DELETE FROM {self.table} WHERE scope=?", (scope,)) > 0

    def scopes(self) -> list[str]:
        self.ensure()
        return [str(r["scope"]) for r in
                self.db.query(f"SELECT scope FROM {self.table} ORDER BY updated_at DESC")]

    def count(self) -> int:
        self.ensure()
        return int(self.db.scalar(f"SELECT COUNT(*) FROM {self.table}", default=0) or 0)


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
