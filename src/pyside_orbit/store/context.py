# src/pyside_orbit/store/context.py
"""store 的两种「句柄」：订阅句柄 ``Subscription`` 与动作上下文 ``ActionContext``。

两者都遵守同一条纪律：**回调异常不冒泡**。订阅回调炸了不该连带业务 action 失败，
``ctx.after`` 的回调炸了也不该把已经成功的 action 变成异常。
"""
from __future__ import annotations

import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # pragma: no cover
    from .base import NovaStore


class _Handle:
    """可撤销的注册（订阅 / 动作钩子）共用的最小实现。"""

    __slots__ = ("_conns", "_alive", "_on_dispose")

    def __init__(self, on_dispose: Callable[[_Handle], None] | None = None) -> None:
        self._conns: list[tuple[Any, Any]] = []
        self._alive = True
        self._on_dispose = on_dispose

    # -- 内部：登记一条 signal→cb 连接
    def _add(self, signal: Any, cb: Callable[..., None]) -> None:
        signal.connect(cb)
        self._conns.append((signal, cb))

    @property
    def alive(self) -> bool:
        return self._alive

    def dispose(self) -> None:
        """幂等：断开全部连接，通知宿主移除自身。"""
        if not self._alive:
            return
        self._alive = False
        for signal, cb in self._conns:
            # 底层对象已销毁（QML 引擎关停 / store 已析构）时断开失败不算错。
            with contextlib.suppress(RuntimeError, TypeError):
                signal.disconnect(cb)
        self._conns.clear()
        if self._on_dispose is not None:
            self._on_dispose(self)

    def __enter__(self) -> _Handle:
        return self

    def __exit__(self, *exc: object) -> None:
        self.dispose()


class Subscription(_Handle):
    """``store.subscribe(cb)`` 的返回值：``dispose()`` 之后回调次数必定为 0。"""

    __slots__ = ()


class Handle(_Handle):
    """``store.on_action(cb)`` 的返回值。"""

    __slots__ = ()


@dataclass(frozen=True)
class ActionContext:
    """一次 action 调用的只读上下文（拦截器据此打点、审计、计时）。

    ``frozen=True`` 只冻结字段赋值；``after`` / ``on_error`` 注册列表本身仍是可变的，
    这是有意的：拦截器需要在拿到 ctx 之后追加回调。

    回调异常一律隔离 —— 写进 ``store.diagnostics()["hook_errors"]``，不打断 action。
    """

    name: str
    args: tuple = ()
    kwargs: dict = field(default_factory=dict)
    store: NovaStore | None = field(default=None, repr=False, compare=False)
    started_at: float = field(default_factory=time.perf_counter)
    _after: list = field(default_factory=list, repr=False, compare=False)
    _error: list = field(default_factory=list, repr=False, compare=False)

    # -- 拦截器 API ------------------------------------------------------
    def after(self, cb: Callable[[Any], None]) -> None:
        """action 正常返回后回调，入参是返回值。"""
        self._after.append(cb)

    def on_error(self, cb: Callable[[BaseException], None]) -> None:
        """action 抛异常时回调（异常本身仍向上抛）。"""
        self._error.append(cb)

    # -- 框架内部 --------------------------------------------------------
    @property
    def elapsed_ms(self) -> float:
        return (time.perf_counter() - self.started_at) * 1000.0

    def _fire_after(self, result: Any) -> None:
        for cb in self._after:
            try:
                cb(result)
            except BaseException as exc:  # noqa: BLE001 - 回调异常必须隔离
                self._report_hook_error("after", exc)

    def _fire_error(self, exc: BaseException) -> None:
        for cb in self._error:
            try:
                cb(exc)
            except BaseException as hook_exc:  # noqa: BLE001
                self._report_hook_error("on_error", hook_exc)

    def _report_hook_error(self, phase: str, exc: BaseException) -> None:
        store = self.store
        if store is not None:
            # 记账失败也不能影响业务
            with contextlib.suppress(Exception):
                store._record_hook_error(f"{self.name}.{phase}: {exc!r}")
