# src/pyside_orbit/store/__init__.py
"""``NovaStore`` —— Pinia 契约在 PySide6 上的企业级落地（Python 侧，零 QML 类型）。

定位：**视图态 / 会话态的单一写入口**。数据态（行、脏标记、Delta）归
``NovaRecordModel``，不要放进 store（两套真相是最常见的翻车点）。

快速开始::

    from pyside_orbit.store import NovaStore, action, computed, store

    @store("cart")
    class CartStore(NovaStore):
        def __init__(self) -> None:
            super().__init__()          # 必须
            self.items: list = []
            self.tax_rate: float = 0.06

        @computed("items", "tax_rate")
        def total(self) -> float:
            return sum(i["price"] for i in self.items) * (1 + self.tax_rate)

        @action
        def add(self, item: dict) -> None:
            self.patch(items=[*self.items, item])

    cart = CartStore()
    engine.rootContext().setContextProperty("cart", cart)   # QML: Text { text: cart.total }

三条硬边界（实测，见 ``tests/test_qtqmlfeatures_contract.py``）：

* ``computed`` 的 ``xxxChanged`` **不触发** → 只能用 ``subscribe`` 订阅叶子字段；
* ``computed`` 依赖 ``computed`` **静默过期** → ``@store`` 注册期自动摊平成叶子；
* ``blockSignals`` 会让 QML 绑定定格 → ``patch`` 屏蔽写完后必须逐键补发。

要求 PySide6 ≥ 6.12.0（``QtQmlFeatures`` 自 6.12 起提供）。
"""
from __future__ import annotations

from .audit import AuditPlugin, AuditRecord, mask_sensitive
from .base import NovaStore
from .budget import BudgetPlugin, BudgetReport
from .context import ActionContext, Handle, Subscription
from .decorators import action, computed, store
from .errors import (
    FieldViolation,
    StoreDisposedError,
    StoreError,
    StoreRegistrationError,
)
from .guard import GuardCounters
from .harness import StoreHarness
from .persist import (
    JsonFileBackend,
    MemoryBackend,
    PersistFailure,
    PersistPlugin,
    StoreBackend,
)
from .registry import StorePlugin, StoreRegistry

__all__ = [
    "ActionContext",
    "AuditPlugin",
    "AuditRecord",
    "BudgetPlugin",
    "BudgetReport",
    "FieldViolation",
    "GuardCounters",
    "Handle",
    "JsonFileBackend",
    "MemoryBackend",
    "NovaStore",
    "PersistFailure",
    "PersistPlugin",
    "StoreBackend",
    "StoreDisposedError",
    "StoreError",
    "StoreHarness",
    "StorePlugin",
    "StoreRegistrationError",
    "StoreRegistry",
    "Subscription",
    "action",
    "computed",
    "mask_sensitive",
    "store",
]
