# src/pyside_orbit/store/registry.py
"""store 注册表与插件协议。

对应 Pinia 的 ``createPinia()`` + ``pinia.use(plugin)``：**注册是全局的、创建是局部的**。
插件在 ``use()`` 之后创建的 store 上生效（已在用的 store 不追溯安装），
这条与 Pinia 一致，避免「装插件把线上对象的通知行为改了」这种难以复盘的事故。
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar, Protocol, runtime_checkable

from .errors import StoreRegistrationError

if TYPE_CHECKING:  # pragma: no cover
    from .base import NovaStore


@runtime_checkable
class StorePlugin(Protocol):
    """插件协议。全部方法可选 —— 用 ``getattr(plugin, "on_action", None)`` 调用。"""

    def on_store_created(self, store: NovaStore) -> None: ...  # noqa: D102

    def on_action(self, ctx: Any) -> None: ...  # noqa: D102

    def on_dispose(self, store: NovaStore) -> None: ...  # noqa: D102


class StoreRegistry:
    """``store_id → store 类`` 的全局表 + 插件列表。"""

    _stores: ClassVar[dict[str, type]] = {}
    _plugins: ClassVar[list[Any]] = []

    # ---------------------------------------------------------- 注册
    @classmethod
    def register(cls, store_id: str, klass: type) -> type:
        if not store_id or not isinstance(store_id, str):
            raise StoreRegistrationError(f"store id 必须是非空字符串: {store_id!r}")
        if store_id in cls._stores:
            existing = cls._stores[store_id]
            raise StoreRegistrationError(
                f"store id 重复: {store_id!r} 已被 {existing.__module__}.{existing.__qualname__} 占用"
            )
        cls._stores[store_id] = klass
        return klass

    @classmethod
    def get(cls, store_id: str) -> type:
        try:
            return cls._stores[store_id]
        except KeyError:
            raise KeyError(
                f"未注册的 store: {store_id!r}；已注册: {sorted(cls._stores)}"
            ) from None

    @classmethod
    def create(cls, store_id: str, **kwargs: Any) -> NovaStore:
        return cls.get(store_id)(**kwargs)

    @classmethod
    def ids(cls) -> tuple[str, ...]:
        return tuple(sorted(cls._stores))

    # ---------------------------------------------------------- 插件
    @classmethod
    def use(cls, plugin: Any) -> None:
        if not isinstance(plugin, StorePlugin):
            missing = [
                name
                for name in ("on_store_created", "on_dispose")
                if not callable(getattr(plugin, name, None))
            ]
            if missing:
                raise TypeError(f"插件缺方法 {missing}: {plugin!r}")
        cls._plugins.append(plugin)

    @classmethod
    def plugin_snapshot(cls) -> tuple[Any, ...]:
        """创建 store 时冻结插件列表，之后 ``use()`` 不影响已创建对象。"""
        return tuple(cls._plugins)

    @classmethod
    def plugins(cls) -> tuple[Any, ...]:
        return tuple(cls._plugins)

    # ---------------------------------------------------------- 测试支持
    @classmethod
    def clear(cls, *, plugins: bool = True) -> None:
        """清空注册表。仅供测试隔离使用，生产代码不要调。"""
        cls._stores.clear()
        if plugins:
            cls._plugins.clear()
