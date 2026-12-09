# src/pyside_orbit/models/delta.py
# 模型层第 1 件：未提交改动集（FireDAC CachedUpdates 的语义核心）。
"""``NovaDeltaSet`` —— 三个集合，记住"用户改了但还没保存"的一切。

## 为什么不是"整行快照对比"

最朴素的撤销实现是"加载时留一份全量副本，提交时逐行 diff"。它在两个地方塌：

* **内存**：10 万行 × 30 列的全量副本是几十 MB，而实际改动通常只有几行。
* **正确性**：全量 diff 无法区分"用户改回原值"和"用户没动过" —— 前者不该产生
  UPDATE，后者更不该。字段级 (old, new) 从根上有这个信息。

## 三条硬语义

1. **改回原值即自动出栈。** ``mark_field`` 发现 ``old == new`` 就把这一项删掉；
   一个行的所有字段都改回去，这行就不再是"已修改"。
2. **删除未提交的新增行 = 撤销新增，不是删除数据库记录。** 对一条还没落库的行
   发 DELETE，轻则影响 0 行（静默失败），重则误删同主键的既有记录。所以
   ``mark_deleted`` 命中新增集合时**从新增里摘掉**，不进删除集合。
3. **删除要留快照。** 撤销删除必须能原样放回，所以删除集合存 ``key -> 行快照``，
   而不是只存主键。

## 与仓储的接口

``to_payload()`` 的产物直接喂给 ``NovaRepository.apply_delta``，也直接存进
``orbit_pending_changes`` —— 内存态、落盘态、提交态三者同构，不需要三套转换。

``payload.updated[*]`` 里同时带 ``changes``（新值，仓储用）和 ``before``（旧值，
撤销用）。仓储只读 ``changes``，所以草稿恢复后依然可以撤销。
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any

# 跨层契约字面量：Delta 载荷里"临时主键"的字段名。
# 定义在这里而不是 import 仓储层，是为了让 models 层**零内部依赖**（可单独拿去用、
# 可单独测）。与 ``repositories.base.KEY_FIELD`` 必须逐字相同 —— 由
# ``tests/test_enterprise_layering.py`` 守着。
KEY_FIELD = "_key"

STATUS_CLEAN = 0
STATUS_CREATED = 1
STATUS_UPDATED = 2
STATUS_DELETED = 3

STATUS_LABELS = {
    STATUS_CLEAN: "正常",
    STATUS_CREATED: "新增",
    STATUS_UPDATED: "修改",
    STATUS_DELETED: "删除",
}


@dataclass
class NovaDeltaSet:
    """一份未提交改动。

    ``key`` 是行的业务主键（字符串化后作字典键）；新增行的 key 是临时标识
    （``tmp:1`` 之类），提交成功后由 ``rebind_created`` 换成真主键。
    """

    _created: dict[str, dict[str, Any]] = field(default_factory=dict)
    _updated: dict[str, dict[str, tuple[Any, Any]]] = field(default_factory=dict)
    _deleted: dict[str, dict[str, Any]] = field(default_factory=dict)

    # ── 标记 ─────────────────────────────────────────────────────
    def mark_created(self, key: str, row: dict[str, Any]) -> None:
        """登记一条新增行。"""
        self._created[str(key)] = dict(row)

    def mark_field(self, key: str, name: str, old: Any, new: Any) -> bool:
        """登记一次字段修改；返回该行是否处于"已修改"状态。

        ``old`` 是调用方看到的当前值，**不是**基线值 —— 基线要取 Delta 里记着的那个。
        否则「0→1→0」会被记成 ``(1, 0)``：既丢掉真正的原始值，又让"改回原样"这条
        语义失效（提交时会发出一次多余的 UPDATE）。
        """
        k = str(key)
        if k in self._created:          # 新增行的改动只更新快照，不算修改
            self._created[k][name] = new
            return False
        pair = self._updated.get(k, {}).get(name)
        baseline = pair[0] if pair is not None else old
        if baseline == new:             # 回到原样：这一项出栈
            fields = self._updated.get(k, {})
            fields.pop(name, None)
            if not fields:
                self._updated.pop(k, None)
            return False
        self._updated.setdefault(k, {})[name] = (baseline, new)
        return True

    def mark_deleted(self, key: str, snapshot: dict[str, Any]) -> bool:
        """登记删除；返回 ``True`` 表示这是一次真正的删除标记。

        若命中的是尚未提交的新增行，则**撤销新增**并返回 ``False`` —— 调用方据此
        把这行从界面上物理移除，而不是画成"待删除"。
        """
        k = str(key)
        if k in self._created:
            self._created.pop(k, None)
            self._updated.pop(k, None)
            return False
        # 已改又删：保留改动记录（撤销删除时要回到"已修改"而不是"干净"），
        # 提交时仓储先 UPDATE 后 DELETE，最终以删除为准。
        self._deleted[k] = dict(snapshot)
        return True

    def mark_restored(self, key: str) -> bool:
        """撤销删除标记（行回到原状态）。"""
        return self._deleted.pop(str(key), None) is not None

    # ── 提交后的收敛 ─────────────────────────────────────────────
    def rebind_created(self, key_map: Mapping[str, Any]) -> dict[str, str]:
        """把临时 key 换成真主键；返回 ``{旧key: 新key}`` 供模型更新行。"""
        out: dict[str, str] = {}
        for temp, real in key_map.items():
            row = self._created.pop(str(temp), None)
            if row is not None:
                row[KEY_FIELD] = real
                out[str(temp)] = str(real)
        return out

    def clear(self) -> None:
        self._created.clear()
        self._updated.clear()
        self._deleted.clear()

    # ── 查询 ─────────────────────────────────────────────────────
    @property
    def created(self) -> Mapping[str, dict[str, Any]]:
        return self._created

    @property
    def updated(self) -> Mapping[str, dict[str, tuple[Any, Any]]]:
        return self._updated

    @property
    def deleted(self) -> Mapping[str, dict[str, Any]]:
        return self._deleted

    def status_of(self, key: str) -> int:
        k = str(key)
        if k in self._created:
            return STATUS_CREATED
        if k in self._deleted:
            return STATUS_DELETED
        if k in self._updated:
            return STATUS_UPDATED
        return STATUS_CLEAN

    @property
    def counts(self) -> dict[str, int]:
        return {"created": len(self._created), "updated": len(self._updated),
                "deleted": len(self._deleted)}

    @property
    def dirty_keys(self) -> set[str]:
        return set(self._created) | set(self._updated) | set(self._deleted)

    @property
    def dirty_count(self) -> int:
        """待提交的**行数**（同一行既改又删只算一行）。"""
        return len(self.dirty_keys)

    @property
    def is_empty(self) -> bool:
        return not (self._created or self._updated or self._deleted)

    def __len__(self) -> int:
        return self.dirty_count

    def __iter__(self) -> Iterator[str]:
        return iter(self.dirty_keys)

    # ── 序列化 ───────────────────────────────────────────────────
    def to_payload(self) -> dict[str, Any]:
        """转成仓储/草稿共用的载荷形态。"""
        return {
            "created": [
                {KEY_FIELD: k, **{f: v for f, v in row.items() if f != KEY_FIELD}}
                for k, row in self._created.items()
            ],
            "updated": [
                {
                    "key": k,
                    "changes": {f: pair[1] for f, pair in fields.items()},
                    "before": {f: pair[0] for f, pair in fields.items()},
                }
                for k, fields in self._updated.items()
            ],
            "deleted": list(self._deleted),
        }

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any] | None) -> NovaDeltaSet:
        """从载荷还原（草稿恢复）；``before`` 缺失时该项不可撤销，只可提交。"""
        delta = cls()
        data = payload or {}
        for row in data.get("created") or []:
            key = str(row.get(KEY_FIELD, "")) or f"tmp:{len(delta._created) + 1}"
            delta._created[key] = {k: v for k, v in row.items() if k != KEY_FIELD}
        for item in data.get("updated") or []:
            key = str(item.get("key", ""))
            if not key:
                continue
            changes = item.get("changes") or {}
            before = item.get("before") or {}
            delta._updated[key] = {
                f: (before.get(f), v) for f, v in changes.items()
            }
        for key in data.get("deleted") or []:
            delta._deleted[str(key)] = {}
        return delta

    def summary(self) -> str:
        c = self.counts
        return f"新增 {c['created']} · 修改 {c['updated']} · 删除 {c['deleted']}"
