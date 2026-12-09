# Pinia → NovaStore 迁移对照

> 适用：已有 Vue/Pinia 前端，或按 Pinia 语义设计过的 store 草稿，要落到 PySide6。
> 目标不是「把 JS 翻译成 Python」，而是**先判断这个 store 该不该存在**，再改写。

## 0. 先做三个判断（比改写更重要）

| 判断 | 结论 | 处置 |
| :--- | :--- | :--- |
| 这个 store 存的是**行数据**吗？ | 是 | **不要迁**：交给 `NovaRecordModel`，store 只留视图态 |
| 用了 Setup Store（`defineStore(() => ...)`）吗？ | 是 | 先改写成 Option Store 形态，再迁（`reset` 语义才成立） |
| getter 带参数吗（`getters: { byId: (s) => (id) => ... }`）？ | 是 | 改成 `action` 查询 + 普通字段承载结果 |

## 1. 语法对照

| Pinia | NovaStore | 备注 |
| :--- | :--- | :--- |
| `defineStore('cart', { ... })` | `@store("cart")` + `class CartStore(NovaStore)` | id 全局唯一 |
| `state: () => ({ items: [], tax: 0.06 })` | `__init__` 里逐行赋值 | 必须调 `super().__init__()`；一次性声明 |
| `getters: { total(s) { ... } }` | `@computed("items", "tax")` + `def total(self) -> float` | **返回注解决定属性类型**，别漏 |
| `actions: { add(item) { ... } }` | `@action` + `def add(self, item: dict)` | action 是唯一受控写入口 |
| `this.items.push(x)` | `self.items = [*self.items, x]` | 原地改不触发 computed 失效 |
| `this.$patch({ a, b })` | `self.patch(a=..., b=...)` | 一次写、每键补发一次 |
| `this.$patch((s) => { ... })` | `self.patch_with(lambda s: ...)` | 回调内读最新值 |
| `this.$reset()` | `self.reset()` | 深拷贝快照 |
| `store.$subscribe(cb)` | `store.subscribe(cb) -> Subscription` | 回调签名 `(name, value)`；**仅叶子** |
| `store.$onAction(cb)` | `store.on_action(cb) -> Handle` | 回调收 `ActionContext` |
| `store.$dispose()` | `store.dispose()` | 之后写会抛 `StoreDisposedError` |
| `store.$state` | `store.state` | 深拷贝快照；不可原地改 |
| `pinia.use(plugin)` | `StoreRegistry.use(plugin)` | 只对之后创建的 store 生效 |

## 2. 一个完整对照

**Pinia（原始）**

```js
export const useCartStore = defineStore('cart', {
  state: () => ({ items: [], taxRate: 0.06 }),
  getters: {
    subtotal: (s) => s.items.reduce((n, i) => n + i.price, 0),
    total() { return this.subtotal * (1 + this.taxRate) },   // 链式
  },
  actions: {
    add(item) { this.$patch({ items: [...this.items, item] }) },
  },
})
```

**NovaStore（改写后）**

```python
from pyside_orbit.store import NovaStore, action, computed, store

@store("cart")
class CartStore(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.items: list = []
        self.tax_rate: float = 0.06

    @computed("items")
    def subtotal(self) -> float:
        return float(sum(i["price"] for i in self.items))

    @computed("subtotal")          # 依赖 computed：@store 会摊平为 ("items",)
    def total(self) -> float:
        return self.subtotal * (1 + self.tax_rate)

    @action
    def add(self, item: dict) -> None:
        self.patch(items=[*self.items, item])
```

三点必须注意：

1. `subtotal` 的返回注解 `-> float` 决定 Q_PROPERTY 类型；漏了注解会变成 `QVariant`，QML 侧要显式转换。
2. 链式 `total` 依赖 `subtotal` 是**允许**的 —— 框架在注册期摊平；但你自己手写 `QtQmlFeatures.computed` 时不会摊平，会静默过期。
3. JS 的 `reduce` 隐含 `0` 初值，Python `sum()` 对空列表返回 `0` 而不是 `0.0`；需要 float 就显式 `float(...)`，否则属性类型会从 `double` 退成 `int`。

## 3. QML 侧改动

| Vue | QML |
| :--- | :--- |
| `{{ cart.total }}` | `text: cart.total` |
| `cart.items.length` | `cart.items.length`（同名，`QVariantList` 支持） |
| `watch(() => cart.total, cb)` | `Connections { target: cart; function onTotalChanged() {...} }` —— **但 computed 的 changed 不触发**，改订阅叶子或由 action 驱动 |
| `storeToRefs(store)` | 不需要：Qt 属性本身就是绑定源 |

## 4. 迁移检查清单

- [ ] 每个 store 都调了 `super().__init__()`
- [ ] 没有 store 继承 store、没有 mixin
- [ ] 所有字段在 `__init__` 一次声明，没有 `self.xxx = ...` 出现在 action 里（写未声明字段会抛）
- [ ] 所有 computed 都有返回注解
- [ ] 没有 `xxxChanged.connect` 指向 computed
- [ ] 列表变更用重新赋值，不用 `append`
- [ ] 订阅都保存了 `Subscription`，页面销毁时 `dispose()`
- [ ] `dispose()` 后同步把 QML 的 `contextProperty` 置 `None`
- [ ] 跑一遍 `scan_paths(["你的业务目录"])` 零告警

## 5. 为什么不做自动改写

方案 V2.0 的 P4 原本写的是「半自动改写脚本」。落地时改为**对照表 + 人工改写**，理由：

1. Pinia 的 options store 里 getter/action 是**任意 JS 表达式**（`this` 绑定、可选链、展开、解构），
   正则改写必然出错，而「改写错了但不报错」比「不改写」危险得多；
2. setup store 与 NovaStore 的声明式 state 语义不兼容，必须先人工重构；
3. 真实迁移里最花时间的不是语法替换，而是 §0 的三个判断（行数据该不该进 store）。

结论：给可执行的对照表 + 检查清单 + 一个跑得通的示例（`examples/store/cart/`），
比给一个 80% 正确率的转换器更省人日，也更不容易埋雷。这条已写进 `docs/STORE.md §13`。
