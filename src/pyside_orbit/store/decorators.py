# src/pyside_orbit/store/decorators.py
"""三个装饰器：``computed`` / ``action`` / ``store``。

``@store`` 是整个方案的核心 40 行，顺序不能换：

```
1  收集 computed 依赖
2  递归摊平（computed→computed 展开成叶子闭包，循环即报错）
3  就地改写 fn._pyside_computed[:]   ← 必须在 auto_properties 之前
4  auto_properties(cls)              ← 生成 Q_PROPERTY + xxxChanged
5  安装 __setattr__ 守卫              ← 必须在 auto_properties 之后（要委托它的 setattr）
6  包裹 __init__                     ← 末尾冻结快照、置 ready
7  校验 + 注册
```

第 3 步是实测发现：``_pyside_computed`` 是**可变 list**，就地改写比「重新装饰」可靠
（``auto_properties`` 重复套用不会重新注册字段）。第 5 步必须在第 4 步之后，
否则拿到的是 ``object.__setattr__``，property setter 不被触发。
"""
from __future__ import annotations

import functools
from collections.abc import Callable
from typing import Any, TypeVar

from PySide6 import QtQmlFeatures
from PySide6.QtCore import QThread

from .base import NovaStore, same_value
from .context import ActionContext
from .errors import FieldViolation, StoreDisposedError, StoreRegistrationError
from .registry import StoreRegistry

_T = TypeVar("_T", bound=type)

computed = QtQmlFeatures.computed
"""``@computed("leaf_a", "leaf_b")``：只读派生属性。

依赖**必须写叶子字段**；写了 computed 名也可以 —— ``@store`` 会摊平（否则外层永久显示旧值）。
"""


def action(fn: Callable[..., Any]) -> Callable[..., Any]:
    """唯一受控写入口：提升 ``_action_depth``，并给拦截器发 ``ActionContext``。"""

    @functools.wraps(fn)
    def wrapper(self: NovaStore, *args: Any, **kwargs: Any) -> Any:
        if getattr(self, "_disposed", False):
            self._counters.note("writes_after_dispose", f"action {fn.__name__}")
            raise StoreDisposedError(f"store {self.store_id!r} 已 dispose，action 不可再调用")

        ctx = ActionContext(name=fn.__name__, args=args, kwargs=kwargs, store=self)
        for handle, cb in list(self._action_hooks):
            if handle.alive:
                cb(ctx)
        for plugin in self._plugins:
            hook = getattr(plugin, "on_action", None)
            if hook is not None:
                try:
                    hook(ctx)
                except BaseException as exc:  # noqa: BLE001 - 插件异常隔离
                    self._counters.note("hook_errors", f"plugin.on_action({type(plugin).__name__}): {exc!r}")

        object.__setattr__(self, "_action_depth", self._action_depth + 1)
        try:
            result = fn(self, *args, **kwargs)
        except BaseException as exc:
            object.__setattr__(self, "_action_depth", self._action_depth - 1)
            ctx._fire_error(exc)
            raise
        object.__setattr__(self, "_action_depth", self._action_depth - 1)
        ctx._fire_after(result)
        return result

    wrapper._store_action = True  # type: ignore[attr-defined]
    return wrapper


def _validate_class(cls: type) -> None:
    if not issubclass(cls, NovaStore):
        raise StoreRegistrationError(f"{cls.__name__} 必须继承 NovaStore")
    if cls.__bases__ != (NovaStore,):
        bases = ", ".join(b.__name__ for b in cls.__bases__)
        raise StoreRegistrationError(
            f"store 必须单继承 NovaStore（当前 bases: {bases}）。"
            "auto_properties 是单层注册：继承 store 或混入 mixin 都会丢字段（合同测试 5）——"
            "请改用组合（在 __init__ 里持有另一个 store 实例）"
        )
    strategy = getattr(cls, "reset_strategy", "to_initial")
    if strategy not in ("to_initial", "to_persisted"):
        raise StoreRegistrationError(f"未知 reset_strategy: {strategy!r}")


def _collect_computed(cls: type) -> dict[str, list[str]]:
    """沿 MRO 收集 computed 函数名 → 声明的依赖（保持原样，未摊平）。"""
    deps: dict[str, list[str]] = {}
    for base in reversed(cls.__mro__):
        if base in (NovaStore, object):
            continue
        if not hasattr(base, "__dict__"):
            continue
        for name, obj in vars(base).items():
            if callable(obj) and hasattr(obj, "_pyside_computed"):
                deps[name] = list(obj._pyside_computed)
    return deps


def _flatten_all(deps: dict[str, list[str]]) -> dict[str, tuple[str, ...]]:
    """把「依赖 computed」展开成叶子闭包；循环依赖在这里就报错（不留到运行时）。"""

    def flatten(name: str, seen: tuple[str, ...] = ()) -> list[str]:
        if name in seen:
            chain = " -> ".join((*seen, name))
            raise StoreRegistrationError(f"@computed 循环依赖: {chain}")
        if name not in deps:
            return [name]
        out: list[str] = []
        for dep in deps[name]:
            for leaf in flatten(dep, (*seen, name)):
                if leaf not in out:
                    out.append(leaf)
        return out

    return {name: tuple(flatten(name)) for name in deps}


def _apply_flatten(cls: type, flat: dict[str, tuple[str, ...]]) -> None:
    """就地改写 ``fn._pyside_computed[:]`` —— 只改本类自己的函数，不污染基类。"""
    for name, obj in list(vars(cls).items()):
        if callable(obj) and hasattr(obj, "_pyside_computed"):
            obj._pyside_computed[:] = list(flat[name])


def _install_setattr(cls: type) -> None:
    """安装写入守卫（线程 / action / 未知字段 / 批量记账）。"""
    qt_set = cls.__setattr__

    def __setattr__(self: NovaStore, key: str, value: Any) -> None:  # noqa: N807
        if key.startswith("_"):
            object.__setattr__(self, key, value)
            return
        # 声明期：__init__ 正在赋初值，此时属性还没注册，一律放行。
        if not getattr(self, "_store_ready", False):
            qt_set(self, key, value)
            return
        if getattr(self, "_disposed", False):
            self._counters.note("writes_after_dispose", key)
            raise StoreDisposedError(f"store {self.store_id!r} 已 dispose，不可写 {key!r}")
        if key not in self._fields:
            self._counters.note("unknown_field_writes", key)
            raise FieldViolation(
                f"{type(self).__name__} 无此字段: {key!r}；字段必须在 __init__ 里一次性声明"
            )
        if QThread.currentThread() is not self.thread():
            self._counters.note("cross_thread_writes", f"写 {key}")
        if self._action_depth == 0 and self._batch_depth == 0:
            self._counters.note("non_action_writes", f"写 {key}")
        if self._batch_depth > 0:
            old = getattr(self, key, None)
            if not same_value(old, value) and key not in self._pending:
                self._pending.append(key)
        qt_set(self, key, value)

    cls.__setattr__ = __setattr__  # type: ignore[method-assign]


def _install_init(cls: type) -> None:
    """包裹 ``__init__``：用户构造结束后冻结快照、校验依赖、置 ready。"""
    orig_init = cls.__init__

    @functools.wraps(orig_init)
    def __init__(self: NovaStore, *args: Any, **kwargs: Any) -> None:  # noqa: N807
        orig_init(self, *args, **kwargs)
        self._finalize_init()

    cls.__init__ = __init__  # type: ignore[method-assign]


def store(store_id: str) -> Callable[[_T], _T]:
    """把一个 ``NovaStore`` 子类注册成 store。"""

    def wrap(cls: _T) -> _T:
        _validate_class(cls)
        deps = _collect_computed(cls)
        flat = _flatten_all(deps)
        _apply_flatten(cls, flat)

        cls = QtQmlFeatures.auto_properties(cls)  # type: ignore[assignment]
        _install_setattr(cls)
        _install_init(cls)

        cls._fields_cache = None
        cls._computed_names = tuple(flat)
        cls._computed_deps = flat
        cls._store_id = store_id
        StoreRegistry.register(store_id, cls)
        return cls

    return wrap
