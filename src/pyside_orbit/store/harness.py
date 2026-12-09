# src/pyside_orbit/store/harness.py
"""``StoreHarness``：无 GUI 的 store 测试台。

断言面刻意限定在**可确定性复现**的四样东西：

* ``state``（当前值的深拷贝）
* **信号次数**（不是「界面是否刷新」—— 无 QML 引擎时无法断言绑定）
* action 调用顺序
* ``diagnostics()`` 里的计数器

不引入假时钟：需要计时的断言由调用方传 ``clock`` 或直接读 ``ctx.elapsed_ms``，
框架不替测试决定「什么算慢」。
"""
from __future__ import annotations

from typing import Any

from .base import NovaStore
from .context import ActionContext, Handle, Subscription


class StoreHarness:
    """用法::

        h = StoreHarness(CartStore)
        h.store.add({"price": 10})
        assert h.changed("total")          # 订阅到了 total 的变化
        assert h.actions() == ["add"]

    传入实例也可以（``StoreHarness(cart)``），此时不会替你构造。
    """

    def __init__(self, target: NovaStore | type[NovaStore], **kwargs: Any) -> None:
        if isinstance(target, type):
            self.store: NovaStore = target(**kwargs)
        else:
            self.store = target
        self._records: list[tuple[str, Any]] = []
        self._action_log: list[str] = []
        self._sub: Subscription | None = self.store.subscribe(self._on_change)
        self._hook: Handle | None = self.store.on_action(self._on_action)

    # -- 采集 ------------------------------------------------------------
    def _on_change(self, name: str, value: Any) -> None:
        self._records.append((name, value))

    def _on_action(self, ctx: ActionContext) -> None:
        self._action_log.append(ctx.name)

    # -- 断言面 ----------------------------------------------------------
    def records(self) -> list[tuple[str, Any]]:
        return list(self._records)

    def changed(self, field: str) -> int:
        """某字段的通知次数（一次 patch 只算一次）。"""
        return sum(1 for name, _ in self._records if name == field)

    def values(self, field: str) -> list[Any]:
        return [value for name, value in self._records if name == field]

    def actions(self) -> list[str]:
        return list(self._action_log)

    def state(self) -> dict[str, Any]:
        return self.store.state

    def diagnostics(self) -> dict[str, Any]:
        return self.store.diagnostics()

    def clear(self) -> None:
        self._records.clear()
        self._action_log.clear()

    # -- 生命周期 --------------------------------------------------------
    def close(self) -> None:
        if self._sub is not None:
            self._sub.dispose()
            self._sub = None
        if self._hook is not None:
            self._hook.dispose()
            self._hook = None
        self.store.dispose()

    def __enter__(self) -> StoreHarness:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
