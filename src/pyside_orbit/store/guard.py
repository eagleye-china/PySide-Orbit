# src/pyside_orbit/store/guard.py
"""写入守卫的记账面：计数器 + 环形缓冲。

为什么单独成文件：这些数字是 ``diagnostics()`` 的唯一来源，也是故障注入测试的断言面。
把它们与守卫逻辑解耦，测试可以直接构造 ``GuardCounters`` 断言「记了几笔」，
不必为了验证一个计数器去起一个 store。

**环形缓冲上限 50**：不设上限的话，一次通知风暴（每帧上千次写）会把内存吃穿，
而且真要看现场时前 50 条已经够了 —— 原型第一版实测 1003 条无人清理。
"""
from __future__ import annotations

from collections import deque
from typing import Any

TAIL_LIMIT = 50


class GuardCounters:
    """四类违规 + 钩子错误 + 通知统计。"""

    __slots__ = (
        "non_action_writes",
        "cross_thread_writes",
        "unknown_field_writes",
        "writes_after_dispose",
        "hook_errors",
        "budget_warnings",
        "budget_errors",
        "notify_total",
        "notify_max_batch",
        "subscriber_cost_max",
        "persist_failures",
        "tail",
    )

    def __init__(self) -> None:
        self.non_action_writes = 0
        self.cross_thread_writes = 0
        self.unknown_field_writes = 0
        self.writes_after_dispose = 0
        self.hook_errors = 0
        self.budget_warnings = 0
        self.budget_errors = 0
        self.notify_total = 0
        self.notify_max_batch = 0
        self.subscriber_cost_max = 0
        self.persist_failures = 0
        self.tail: deque[str] = deque(maxlen=TAIL_LIMIT)

    # -- 记账 ------------------------------------------------------------
    def note(self, kind: str, detail: str) -> None:
        """``kind`` 是计数器字段名；未知 kind 只记 tail 不计数（扩展时不必改这里）。"""
        if hasattr(self, kind):
            setattr(self, kind, getattr(self, kind) + 1)
        self.tail.append(f"{kind}: {detail}")

    def count(self, kind: str) -> None:
        if hasattr(self, kind):
            setattr(self, kind, getattr(self, kind) + 1)

    def observe_notify(self, keys: int, subscribers: int) -> None:
        """一次提交的通知数与其订阅成本（通知数 × 活跃订阅者数）。"""
        self.notify_total += keys
        if keys > self.notify_max_batch:
            self.notify_max_batch = keys
        cost = keys * subscribers
        if cost > self.subscriber_cost_max:
            self.subscriber_cost_max = cost

    # -- 导出 ------------------------------------------------------------
    def as_dict(self) -> dict[str, Any]:
        return {
            "non_action_writes": self.non_action_writes,
            "cross_thread_writes": self.cross_thread_writes,
            "unknown_field_writes": self.unknown_field_writes,
            "writes_after_dispose": self.writes_after_dispose,
            "hook_errors": self.hook_errors,
            "budget_warnings": self.budget_warnings,
            "budget_errors": self.budget_errors,
            "notify_total": self.notify_total,
            "notify_max_batch": self.notify_max_batch,
            "subscriber_cost_max": self.subscriber_cost_max,
            "persist_failures": self.persist_failures,
        }

    @property
    def violations(self) -> int:
        return (
            self.non_action_writes
            + self.cross_thread_writes
            + self.unknown_field_writes
            + self.writes_after_dispose
            + self.hook_errors
        )
