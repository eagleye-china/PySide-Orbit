# src/pyside_orbit/repositories/base.py
# 仓储层：唯一写 SQL 的地方。
"""``NovaRepository`` —— 表级 CRUD + 分页 + 字段级批量提交。

## 它守的三条线

**1）SQL 只在这里出现。** QML 里没有字符串拼接的 ``WHERE``，桥接层不 import 驱动，
模型层根本不知道有 SQL 这回事。

**2）标识符白名单，值一律参数化。** 表名/列名不可能参数化，只能拼进语句，所以
走 :func:`quote_ident` 的正则白名单（``[A-Za-z_][A-Za-z0-9_]*``）；任何其它字符
直接抛错而不是转义 —— 转义规则千奇百怪，白名单只有一种结果。值全部 ``?`` 占位。

**3）批量提交是字段级 diff，不是整行回写。** 用户改了 20 行里的 3 个单元格，
只应发出 3 条只含变化列的 UPDATE（同列集还能合并成一次 ``executemany``）。
整行回写看着省事，代价是：并发覆盖别人的改动、触发多余的行级触发器、
审计日志里全是"没变的字段也变了"。

## Delta 载荷格式

``apply_delta`` 吃的是 ``NovaDeltaSet.to_payload()`` 的产物，也是
``orbit_pending_changes`` 里草稿的格式 —— 内存态、落盘态、提交态三者同构::

    {
      "created": [{"_key": "tmp-1", "title": "新任务", "done": 0}],
      "updated": [{"key": 7, "changes": {"done": 1}}],
      "deleted": [9, 12]
    }
"""
from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..db import NovaDatabase, NovaDbError, NovaUnitOfWork, quote_ident

_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_ORDER = re.compile(r"^\s*(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]*)\s*(ASC|DESC)?\s*$", re.I)
# 参数个数的保守上限：SQLite 默认 999，取 500 留足余量。
_IN_CHUNK = 500
KEY_FIELD = "_key"
"""Delta 里临时主键的字段名（新增行尚未落库时用于回填映射）。"""


@dataclass(frozen=True)
class NovaPage:
    """一页数据 + 总数（分页模型只需这两个信息就能画出滚动条）。"""

    rows: list[dict[str, Any]]
    total: int
    offset: int
    limit: int

    @property
    def has_more(self) -> bool:
        return self.offset + len(self.rows) < self.total

    @property
    def loaded(self) -> int:
        return self.offset + len(self.rows)


@dataclass
class NovaDeltaResult:
    """一次批量提交的结果。"""

    inserted: int = 0
    updated: int = 0
    deleted: int = 0
    audited: int = 0
    created_keys: dict[str, Any] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return self.inserted + self.updated + self.deleted

    def summary(self) -> str:
        return f"新增 {self.inserted} · 修改 {self.updated} · 删除 {self.deleted}"


def _safe_where(where: str) -> str:
    """拒绝明显的注入拼装痕迹（``;`` / 注释），保留参数占位符。"""
    if ";" in where or "--" in where or "/*" in where:
        raise NovaDbError(f"非法 WHERE 片段：{where!r}")
    return where


def _safe_order(order: str) -> str:
    if not order.strip():
        return ""
    parts = []
    for item in order.split(","):
        m = _ORDER.match(item)
        if not m:
            raise NovaDbError(f"非法 ORDER BY 项：{item!r}")
        parts.append(f"{quote_ident(m.group(1))} {m.group(2) or 'ASC'}".strip())
    return ", ".join(parts)


def _json(value: Any) -> str | None:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)


class NovaRepository:
    """单表仓储。

    ::

        tasks = NovaRepository(db, "task", primary_key="id",
                               columns=("title", "done", "prio"), audit=audit)
        page = tasks.page(offset=0, limit=100, order="id DESC")
        with db.unit_of_work() as uow:
            tasks.apply_delta(payload, actor="zhang", uow=uow)

    Args:
        database: ``NovaDatabase``。
        table: 表名（白名单校验）。
        primary_key: 主键列名。
        columns: 可写列白名单；为空时**放行**任意合法标识符（不推荐）。
        audit: 可选的 ``NovaAuditRepository``；给了就自动记审计。
        default_order: 未显式指定排序时的默认排序。
    """

    def __init__(self, database: NovaDatabase, table: str, *,
                 primary_key: str = "id", columns: Sequence[str] = (),
                 audit: Any = None, default_order: str = "") -> None:
        self.db = database
        self.table = table
        self.primary_key = primary_key
        self.columns = tuple(columns)
        self.audit = audit
        self.default_order = default_order
        self._t = quote_ident(table, database.dialect)
        self._pk = quote_ident(primary_key, database.dialect)
        for col in self.columns:
            quote_ident(col, database.dialect)

    # ── 内部：写入值校验 ─────────────────────────────────────────
    def _writable(self, columns: Iterable[str]) -> list[str]:
        out = []
        for col in columns:
            quote_ident(col, self.db.dialect)
            if self.columns and col not in self.columns:
                raise NovaDbError(f"列 {col!r} 不在 {self.table} 的可写列白名单内")
            out.append(col)
        return out

    def _where(self, where: str, params: Sequence[Any]) -> tuple[str, tuple[Any, ...]]:
        clause = f" WHERE {_safe_where(where)}" if where.strip() else ""
        return clause, tuple(params)

    # ── 读 ───────────────────────────────────────────────────────
    def get(self, key: Any, *, uow: NovaUnitOfWork | None = None) -> dict[str, Any] | None:
        sql = f"SELECT * FROM {self._t} WHERE {self._pk}=?"
        return (uow.query_one if uow else self.db.query_one)(sql, (key,))

    def exists(self, key: Any) -> bool:
        sql = f"SELECT 1 AS hit FROM {self._t} WHERE {self._pk}=?"
        return (self.db.query_one(sql, (key,)) or {}).get("hit") == 1

    def count(self, where: str = "", params: Sequence[Any] = ()) -> int:
        clause, args = self._where(where, params)
        value = self.db.scalar(f"SELECT COUNT(*) FROM {self._t}{clause}", args, default=0)
        return int(value or 0)

    def select(self, *, where: str = "", params: Sequence[Any] = (),
               order: str = "", limit: int | None = None, offset: int = 0,
               uow: NovaUnitOfWork | None = None) -> list[dict[str, Any]]:
        clause, args = self._where(where, params)
        sort = _safe_order(order or self.default_order)
        sql = f"SELECT * FROM {self._t}{clause}"
        if sort:
            sql += f" ORDER BY {sort}"
        if limit is not None:
            sql += " LIMIT ? OFFSET ?"
            args = (*args, int(limit), max(0, int(offset)))
        run = uow.query if uow else self.db.query
        return run(sql, args)

    def page(self, offset: int = 0, limit: int = 100, *, where: str = "",
             params: Sequence[Any] = (), order: str = "",
             uow: NovaUnitOfWork | None = None) -> NovaPage:
        """取一页 + 总数。``COUNT`` 与 ``SELECT`` 走同一 where，账实必然一致。"""
        rows = self.select(where=where, params=params, order=order,
                           limit=limit, offset=offset, uow=uow)
        total = self.count(where, params)
        return NovaPage(rows=rows, total=total, offset=max(0, offset), limit=limit)

    def pluck(self, column: str, *, where: str = "", params: Sequence[Any] = (),
              order: str = "", limit: int | None = None) -> list[Any]:
        """取单列（下拉选项、导出主键等）。排序与 ``select`` 同口径。"""
        quote_ident(column, self.db.dialect)
        clause, args = self._where(where, params)
        sort = _safe_order(order or self.default_order)
        sql = f"SELECT {quote_ident(column)} FROM {self._t}{clause}"
        if sort:
            sql += f" ORDER BY {sort}"
        if limit is not None:
            sql += " LIMIT ?"
            args = (*args, int(limit))
        rows = self.db.query(sql, args)
        return [next(iter(r.values())) for r in rows]

    # ── 写 ───────────────────────────────────────────────────────
    # 公开入口与内部入口成对出现：公开的负责"开事务 + 记审计"，内部的只发 SQL。
    # 分开的原因：apply_delta 已经在一个大事务里，再让每条语句各开事务会碎成 N 笔，
    # 也会把审计记两遍（apply_delta 自己按批次记）。
    def insert(self, values: dict[str, Any], *, uow: NovaUnitOfWork | None = None,
               actor: str = "") -> Any:
        if uow is not None:
            return self._insert(uow, values, actor=actor)
        with self.db.unit_of_work(name="insert") as outer:
            return self._insert(outer, values, actor=actor)

    def _insert(self, uow: NovaUnitOfWork, values: dict[str, Any], *,
                actor: str = "") -> Any:
        cols = self._writable(values.keys())
        if not cols:
            raise NovaDbError("insert 需要至少一个字段")
        placeholders = ", ".join("?" for _ in cols)
        sql = (f"INSERT INTO {self._t} ({', '.join(quote_ident(c, self.db.dialect) for c in cols)})"
               f" VALUES ({placeholders})")
        new_id = uow.insert(sql, tuple(values[c] for c in cols))
        if self.audit is not None:
            self.audit.log("insert", self.table, new_id, before=None, after=dict(values),
                           actor=actor, uow=uow)
        return new_id

    def insert_many(self, rows: Sequence[dict[str, Any]], *,
                    uow: NovaUnitOfWork | None = None, actor: str = "") -> int:
        """批量插入（同一列集，一次 ``executemany``）—— 导入场景的主通道。

        审计只记**一条汇总**：一万行导入记一万条审计会把台账变成第二个业务表。
        要逐行留痕的场景请走 ``apply_delta``（那里的量级是"用户手输的几行"）。
        """
        if not rows:
            return 0
        cols = self._writable(rows[0].keys())
        for row in rows:
            if set(row.keys()) != set(cols):
                raise NovaDbError("insert_many 要求所有行拥有相同的键集合")
        placeholders = ", ".join("?" for _ in cols)
        sql = (f"INSERT INTO {self._t} ({', '.join(quote_ident(c, self.db.dialect) for c in cols)})"
               f" VALUES ({placeholders})")
        payload = [tuple(row[c] for c in cols) for row in rows]
        if uow is not None:
            return self._insert_many(uow, sql, payload, rows, actor=actor)
        with self.db.unit_of_work(name="insert-many") as outer:
            return self._insert_many(outer, sql, payload, rows, actor=actor)

    def _insert_many(self, uow: NovaUnitOfWork, sql: str, payload: list[tuple],
                     rows: Sequence[dict[str, Any]], *, actor: str = "") -> int:
        count = uow.executemany(sql, payload)
        if self.audit is not None:
            self.audit.log("insert_many", self.table, "", before=None,
                           after={"count": len(rows), "sample": dict(rows[0])},
                           actor=actor, uow=uow)
        return count

    def update(self, key: Any, changes: dict[str, Any], *,
               uow: NovaUnitOfWork | None = None, actor: str = "") -> int:
        if uow is not None:
            return self._update(uow, key, changes, actor=actor)
        with self.db.unit_of_work(name="update") as outer:
            return self._update(outer, key, changes, actor=actor)

    def _update(self, uow: NovaUnitOfWork, key: Any, changes: dict[str, Any], *,
                actor: str = "") -> int:
        cols = self._writable(changes.keys())
        if not cols:
            return 0
        before = self._snapshot_before(uow, key, cols) if self.audit is not None else None
        assignments = ", ".join(f"{quote_ident(c, self.db.dialect)}=?" for c in cols)
        affected = uow.execute(
            f"UPDATE {self._t} SET {assignments} WHERE {self._pk}=?",
            (*[changes[c] for c in cols], key),
        )
        if self.audit is not None and affected:
            self.audit.log("update", self.table, key, before=before,
                           after={c: changes[c] for c in cols}, actor=actor, uow=uow)
        return affected

    def delete(self, key: Any, *, uow: NovaUnitOfWork | None = None,
               actor: str = "") -> int:
        if uow is not None:
            return self._delete(uow, key, actor=actor)
        with self.db.unit_of_work(name="delete") as outer:
            return self._delete(outer, key, actor=actor)

    def _delete(self, uow: NovaUnitOfWork, key: Any, *, actor: str = "") -> int:
        before = self.get(key, uow=uow) if self.audit is not None else None
        affected = uow.execute(f"DELETE FROM {self._t} WHERE {self._pk}=?", (key,))
        if self.audit is not None and affected:
            self.audit.log("delete", self.table, key, before=before, after=None,
                           actor=actor, uow=uow)
        return affected

    def delete_many(self, keys: Sequence[Any], *, uow: NovaUnitOfWork | None = None,
                    actor: str = "") -> int:
        if not keys:
            return 0
        if uow is not None:
            return self._delete_many(uow, keys, actor=actor)
        with self.db.unit_of_work(name="delete-many") as outer:
            return self._delete_many(outer, keys, actor=actor)

    def _delete_many(self, uow: NovaUnitOfWork, keys: Sequence[Any], *,
                     actor: str = "") -> int:
        keys = [k for k in keys if k is not None]
        if not keys:
            return 0
        snapshots = ({k: self.get(k, uow=uow) for k in keys}
                     if self.audit is not None else {})
        removed = 0
        for start in range(0, len(keys), _IN_CHUNK):
            chunk = keys[start:start + _IN_CHUNK]
            marks = ", ".join("?" for _ in chunk)
            removed += uow.execute(
                f"DELETE FROM {self._t} WHERE {self._pk} IN ({marks})", tuple(chunk))
        if self.audit is not None:
            for k in keys:
                self.audit.log("delete", self.table, k, before=snapshots.get(k),
                               after=None, actor=actor, uow=uow)
        return removed

    def clear(self, where: str = "", params: Sequence[Any] = (), *,
              actor: str = "") -> int:
        clause, args = self._where(where, params)
        if self.audit is not None:
            # 清空是"一条语句删一片"，逐行留痕没有意义；记一条范围审计。
            self.audit.log("clear", self.table, "", before={"where": where or "ALL"},
                           after={"params": list(args)}, actor=actor)
        return self.db.execute(f"DELETE FROM {self._t}{clause}", args)

    # ── 批量提交（FireDAC CachedUpdates / ApplyUpdates） ──────────
    def apply_delta(self, payload: dict[str, Any], *, actor: str = "",
                    uow: NovaUnitOfWork | None = None) -> NovaDeltaResult:
        """把一份 Delta 在一个事务里落库，并（可选）逐条写审计。

        返回的 ``created_keys`` 是「临时 key → 真主键」映射：模型层据此把
        新增行的临时标识换成数据库主键，换完就不需要重查全表。
        """
        if uow is not None:
            return self._apply(uow, payload, actor)
        with self.db.unit_of_work(name="apply-delta") as outer:
            return self._apply(outer, payload, actor)

    def _apply(self, uow: NovaUnitOfWork, payload: dict[str, Any],
               actor: str) -> NovaDeltaResult:
        result = NovaDeltaResult()
        created = payload.get("created") or []
        updated = payload.get("updated") or []
        deleted = payload.get("deleted") or []

        # 1) 新增：逐条 INSERT 以拿到自增主键（数量级是"用户手输的几行"，
        #    大批量导入走 insert_many）。
        for row in created:
            values = {k: v for k, v in row.items() if k != KEY_FIELD}
            new_id = self._insert(uow, values, actor=actor)
            temp_key = str(row.get(KEY_FIELD, "")) if KEY_FIELD in row else ""
            if temp_key:
                result.created_keys[temp_key] = new_id
            result.inserted += 1
            if self.audit is not None:
                result.audited += 1

        # 2) 修改：按"变化列集合"分组，同组一次 executemany。
        #    这是 Array DML 的落点：20 行改同一列 → 1 次往返。
        groups: dict[tuple[str, ...], list[tuple[Any, ...]]] = {}
        before_rows: dict[tuple[str, ...], list[dict[str, Any]]] = {}
        for item in updated:
            key = item.get("key")
            changes = item.get("changes") or {}
            if key is None or not changes:
                continue
            cols = self._writable(changes.keys())
            sig = tuple(cols)
            groups.setdefault(sig, []).append((*[changes[c] for c in cols], key))
            if self.audit is not None:
                before_rows.setdefault(sig, []).append(
                    {"key": key, "before": self._snapshot_before(uow, key, cols)}
                )
        for sig, args_list in groups.items():
            assignments = ", ".join(f"{quote_ident(c, self.db.dialect)}=?" for c in sig)
            sql = f"UPDATE {self._t} SET {assignments} WHERE {self._pk}=?"
            result.updated += uow.executemany(sql, args_list)
            if self.audit is not None:
                by_key = {b["key"]: b["before"] for b in before_rows.get(sig, [])}
                for args in args_list:
                    key = args[-1]
                    after = dict(zip(sig, args[:-1], strict=False))
                    before = by_key.get(key)
                    if before == after:
                        # 值未变（宿主传了同值）：不发噪音审计，但仍计入 updated 影响行数
                        continue
                    self.audit.log("update", self.table, key, before=before,
                                   after=after, actor=actor, uow=uow)
                    result.audited += 1

        # 3) 删除：IN 分块（避开 SQLite 的参数上限）。
        if deleted:
            keys = [d for d in deleted if d is not None]
            result.deleted += self._delete_many(uow, keys, actor=actor)
            if self.audit is not None:
                result.audited += len(keys)
        return result

    def _snapshot_before(self, uow: NovaUnitOfWork, key: Any,
                         cols: Sequence[str]) -> dict[str, Any] | None:
        """审计用：只取**将要被改的列**的旧值，不取整行。"""
        sel = ", ".join(quote_ident(c, self.db.dialect) for c in cols)
        row = uow.query_one(f"SELECT {sel} FROM {self._t} WHERE {self._pk}=?", (key,))
        return dict(row) if row else None
