# src/pyside_orbit/store/budget.py
"""通知预算插件：按 **action 粒度** 给「一次业务操作炸了多少次通知」记账。

为什么要换成 action 粒度（方案 V2.0 §6.4 的实测推论）：

> 成本大头不是「写」，而是「每次通知跨进 Python 一个订阅者（≈6.7 µs）」。
> 10 个订阅者 × 250 次写 = 一帧预算耗尽 —— 真正的问题是有 10 个订阅者。

阈值（本机实测校准，见 docs/STORE.md §性能护栏）：

* ``warn  200``  —— ≈ 1.7 ms，肉眼无感，但已是「忘了 patch」的坏味道
* ``error 2000`` —— ≈ 17 ms，必掉一帧

**不做自动降级**：把逐键通知合并成「一次 batch 通知」会让 QML 侧丢失字段级依赖，
是比掉帧更坏的 bug。``diagnostics()["degraded"]`` 恒为 False，如实反映这一点。
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from .context import ActionContext


@dataclass(frozen=True)
class BudgetReport:
    store_id: str
    action: str
    notifications: int
    level: str  # "ok" | "warn" | "error"


class BudgetPlugin:
    def __init__(
        self,
        *,
        warn: int = 200,
        error: int = 2000,
        sink: Callable[[BudgetReport], None] | None = None,
    ) -> None:
        if warn <= 0 or error <= warn:
            raise ValueError(f"阈值必须满足 0 < warn < error，收到 warn={warn} error={error}")
        self.warn = warn
        self.error = error
        self._sink = sink

    # -- 插件协议 --------------------------------------------------------
    def on_store_created(self, store: Any) -> None:  # noqa: ARG002 - 协议占位
        return None

    def on_action(self, ctx: ActionContext) -> None:
        store = ctx.store
        if store is None:
            return
        counters = store._counters
        start = counters.notify_total

        def finish(_value: Any = None) -> None:
            delta = counters.notify_total - start
            if delta > self.error:
                level = "error"
                counters.note("budget_errors", f"{ctx.name} 通知 {delta} 次")
            elif delta > self.warn:
                level = "warn"
                counters.note("budget_warnings", f"{ctx.name} 通知 {delta} 次")
            else:
                level = "ok"
            if self._sink is not None and level != "ok":
                self._sink(BudgetReport(store.store_id, ctx.name, delta, level))

        ctx.after(finish)
        ctx.on_error(lambda _exc: finish())

    def on_dispose(self, store: Any) -> None:  # noqa: ARG002 - 协议占位
        return None
