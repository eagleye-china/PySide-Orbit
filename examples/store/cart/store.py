"""购物车 store（demo 用）：演示「视图态 + 受控写 + 派生值」三件套。"""
from __future__ import annotations

from pyside_orbit.store import NovaStore, action, computed, store


@store("demo:cart")
class CartStore(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.items: list = []
        self.tax_rate: float = 0.06

    @computed("items")
    def subtotal(self) -> float:
        return float(sum(self.items))

    @computed("subtotal")  # 链式：注册期被摊平为 ("items",)
    def total(self) -> float:
        return round(self.subtotal * (1 + self.tax_rate), 2)

    @action
    def add(self, price: float) -> None:
        if price <= 0:
            return
        self.patch(items=[*self.items, float(price)])

    @action
    def clear(self) -> None:
        self.patch(items=[])
