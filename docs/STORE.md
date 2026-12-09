# NovaStore · 视图态单一写入口

> 状态：**0.4.0 起随 `pyside-orbit` 提供（`pyside_orbit.store`）** · 要求 PySide6 ≥ 6.12.0
> 契约来源：Pinia（Option Store 语义）· 事实底座：`tests/test_qtqmlfeatures_contract.py`（8 条合同测试）
> 方案全文：`output/novastore-20261209/NovaStore-Pinia契约落地实施方案-V2.0.md`

## 1. 定位与边界

| 状态类型 | 归属 | 例子 |
| :--- | :--- | :--- |
| **数据态**（行、脏标记、Delta） | `NovaRecordModel` + `NovaDeltaSet` | 表格里的 800 条工单 |
| **视图态**（筛选、排序、选中、分页游标） | **`NovaStore`** | 「只看未完成」「按优先级排」 |
| **会话态**（当前用户、主题、语言） | **`NovaStore`** | 三象主题、登录身份 |

铁律：**store 不得缓存行数据副本**。一旦缓存，就有两份脏标记和两套刷新时机，界面上会同时出现
「改了没保存」和「保存了没改」。

`store` 是零内部依赖的叶子包（`tests/test_enterprise_layering.py` 以 `store: []` 用 AST 守着）：
持久化与异步一律由宿主注入，store 不 import `db` / `workers`。

## 2. 为什么要求 PySide6 ≥ 6.12.0

`@auto_properties` / `@computed` 来自 **`PySide6.QtQmlFeatures`**（6.12.0 新增，PYSIDE-3302）。
6.8–6.11 没有这个模块，只能自研 400–600 行的描述符 + 动态信号等价物，且两套语义必须长期一致。
本库选择抬地板，而不是维护双实现。

## 3. 30 秒用法

```python
from pyside_orbit.store import NovaStore, action, computed, store

@store("cart")
class CartStore(NovaStore):
    def __init__(self) -> None:
        super().__init__()                      # 必须：QObject 初始化 + 内部状态
        self.items: list = []                   # 声明即注册（一次性，禁动态追加）
        self.tax_rate: float = 0.06

    @computed("items", "tax_rate")              # 依赖写叶子字段
    def total(self) -> float:
        return sum(i["price"] for i in self.items) * (1 + self.tax_rate)

    @computed("total")                          # 依赖 computed 也可以：注册期自动摊平
    def total_cents(self) -> int:
        return round(self.total * 100)

    @action                                     # 唯一受控写入口
    def add(self, item: dict) -> None:
        self.patch(items=[*self.items, item])
```

```python
cart = CartStore()
engine.rootContext().setContextProperty("cart", cart)
```

```qml
Text { text: cart.total }        // 自动刷新（Qt 内部依赖捕获）
```

## 4. 契约对照（9 等价 / 2 明确不等价）

| Pinia | `NovaStore` | 等价度 |
| :--- | :--- | :--- |
| `defineStore(id, options)` | `@store("id")` + `class X(NovaStore)` | 等价 |
| `state: () => ({})` | 子类 `__init__` 中一次性赋值 | 等价 |
| `getters` | `@computed("leaf_a", "leaf_b")` | 等价（依赖需摊平，框架已做） |
| `actions` | `@action` | 等价（多一层写入守卫） |
| `$patch(obj)` | `patch(**kw)` | 等价 |
| `$patch(fn)` | `patch_with(lambda s: ...)` | 等价 |
| `$reset()` | `reset()` | 等价（深拷贝快照） |
| `$subscribe(cb)` | `subscribe(cb) -> Subscription` | 等价（**仅叶子字段**） |
| `$onAction(cb)` | `on_action(cb) -> Handle` | 等价 |
| `$dispose()` | `dispose()` | 等价 |
| `$state` | `state`（深拷贝 dict） | **弱等价**：快照，非活引用；替换走 `replace_state()` |
| Setup Store | 不支持 | **不等价**：与 `__init__` 声明式 state 冲突，`reset` 无语义 |
| `$` 前缀命名 | 本地化命名 | **不等价**：Python 语法不允许 |

## 5. 六个会直接出事故的坑

每一条都有合同测试锁死（`tests/test_qtqmlfeatures_contract.py`），Qt 升级后先跑它。

| # | 坑 | 现象 | 框架怎么处理 |
| :-- | :--- | :--- | :--- |
| 1 | computed 的 `xxxChanged` **不随依赖触发** | `store.totalChanged.connect(...)` 永远收不到回调，且无异常 | `subscribe` 只挂叶子；`scan` 静态拦截这种写法 |
| 2 | 链式 computed **静默过期** | 界面显示旧值，Python 侧读也是旧值，不报错 | `@store` 注册期递归摊平成叶子闭包；循环依赖直接报错 |
| 3 | `blockSignals` 让 QML 绑定定格 | 「数据对了、界面不动」 | `patch` 屏蔽写完后**补发叶子 + 每个 computed 的 changed** |
| 4 | 跨线程写**静默成功** | 随机崩溃 / 偶发脏读 | `__setattr__` 比对线程，记 `cross_thread_writes` |
| 5 | 动态加字段**静默失效** | Python 能读，QML 永远看不到，`reset` 也不还原 | `_ready` 之后写未知字段直接抛 `FieldViolation` |
| 6 | 双装饰 / 继承 store **丢字段** | 新字段不进属性表 | 注册期拒绝「store 继承 store」与 mixin，用组合代替 |

> 坑 3 的细节值得单独记：**只补发叶子信号不够**。实测 `blockSignals` 期间写叶子后，
> 即使补发 `itemsChanged`，绑定到 computed 的 QML 仍定格；必须再补发 `totalChanged`
> 才恢复。`NovaStore._batch` 的收尾因此是两段式。

## 6. 写入语义

```python
store.patch(items=[...], tax_rate=0.1)   # 过滤未变 → 屏蔽 → 写 → 解除 → 逐键补发
store.patch_with(lambda s: s.items.append(x))  # 回调内读最新值，信号在返回后统一补发
store.reset()                             # 回初值（深拷贝快照）
store.reset(strategy="to_persisted")      # 回盘上那一版（持久化 store）
store.replace_state({...})                # 全量替换，必须覆盖所有叶子字段
```

**`patch` 的收益不是「通知变少」**（Qt 绑定本来就按事件循环合并），而是：

1. 一致性窗口：QML 不会看到「只写了 2 个字段」的中间态；
2. 订阅去重：一次 patch 一次回调，而不是 5 次；
3. 审计一条：一次业务操作 = 一条台账。

代价是约 +20% 单次开销。**语义需要原子性才用 `patch`，纯赋值不要包 `patch`。**

`@action` 抛异常时此前写入**不回滚**（Qt 属性没有事务）。需要原子性用两种范式：

```python
snap = store.state                       # 范式 A：快照回滚
ctx.on_error(lambda e: store.replace_state(snap))

def update(s):                           # 范式 B：先算后提交
    price = compute(s)
    s.patch(total=price)
store.patch_with(update)
```

## 7. Getters 的边界

* **缓存失效以「写」为单位**：`store.items.append(x)` 原地改不失效，
  必须 `store.items = [*store.items, x]`（这也是 `patch` 的推荐写法）。
* **不要绑高频 computed**：computed 读 ≈1.8 µs，滚动/动画路径请绑普通字段，
  由 action 在 `patch` 里同步写入派生值。
* `dependencies()` 返回摊平后的依赖图，排障时先看它。

## 8. 守卫与诊断

```python
store.diagnostics()
# {
#   "store_id": "cart", "fields": 6, "computed": 3, "subscriptions": 2,
#   "non_action_writes": 0, "cross_thread_writes": 0, "unknown_field_writes": 0,
#   "writes_after_dispose": 0, "hook_errors": 0,
#   "notify_total": 128, "notify_max_batch": 37,
#   "notify_per_loop_max": 74, "subscriber_cost_max": 222,
#   "persist_failures": 0, "degraded": false, ...
# }
```

| 指标 | 含义 | 建议动作 |
| :--- | :--- | :--- |
| `non_action_writes` | `_action_depth == 0` 时的叶子写 | 开发期告警；CI 里可升级为失败 |
| `cross_thread_writes` | 线程不等 | 一律修：改用 `NovaTaskPool` 回 GUI 线程 |
| `unknown_field_writes` | 写未声明字段 | 一律修：字段必须在 `__init__` 声明 |
| `writes_after_dispose` | `dispose()` 后访问 | 检查 QML 是否仍持有对象 |
| `notify_per_loop_max` | 单事件循环通知数 | > 200 坏味道，> 2000 必掉帧 |
| `subscriber_cost_max` | 通知数 × 活跃订阅者 | > 5000 说明订阅者太多，而不是写太多 |
| `persist_failures` | 恢复/落盘失败 | 看 `violations_tail` 的具体原因 |
| `degraded` | 聚合降级模式 | **恒为 false**：本库不做自动降级（见 §10） |

## 9. 插件

```python
from pyside_orbit.store import AuditPlugin, BudgetPlugin, PersistPlugin, StoreRegistry

StoreRegistry.use(AuditPlugin(payload=True))                    # 一次 action 一条台账
StoreRegistry.use(BudgetPlugin(warn=200, error=2000))           # 按 action 粒度算通知量
StoreRegistry.use(PersistPlugin(backend, version=2, migrations={1: v1_to_v2}))
```

* 插件**只对 `use()` 之后创建的 store 生效**（与 Pinia 一致），避免改已在用对象的行为；
* 审计默认不记 payload，只有类上声明 `__audit_fields__` 的字段进日志，敏感字段强制 `***`；
* 持久化后端是注入的窄接口（`load` / `save`），`JsonFileBackend` 零依赖可用，
  生产可包一层 `NovaDatabase`——store 本身不 import `db`。

## 10. 性能护栏（本机实测，PySide6 6.12.0 / Python 3.14.7）

| 场景 | 实测 |
| :--- | :--- |
| 裸赋值（无订阅者） | 1.77 µs |
| 赋值 + 1 个 Python 订阅者 | 8.5 µs（跨语言回调 ≈6.7 µs） |
| computed 读（命中缓存） | 1.8 µs |
| 写入守卫（类级字段缓存） | 3.08 µs（1.7x）；每写扫 metaobject 是 4.0x |
| `patch` 单字段 | ≈ 直写 × 1.20 |
| 一帧预算（16.7 ms） | ≈ 9,400 次裸写 / ≈ 1,965 次带订阅写 |

结论：**成本大头是「每次通知跨进 Python 一个订阅者」，不是「写」**。所以护栏统计
「通知数 × 订阅者数」；10 个订阅者 × 250 次写就耗尽一帧 —— 该砍的是订阅者。

## 11. CI 门禁

```python
from pyside_orbit.store.scan import scan_paths
issues = scan_paths(["src", "app/stores"])
raise SystemExit("\n".join(map(str, issues))) if issues else None
```

| 规则 | 拦截 |
| :--- | :--- |
| `pinia-name` | 源码出现 `$patch` / `$reset` 等 Pinia 原名（Python 语法不合法） |
| `computed-sub` | `xxxChanged.connect(...)` 的目标是 `@computed`（永不触发） |
| `qtqml-direct` | `stores/` 目录直接 import `QtQmlFeatures`（业务层不该感知） |

其余门禁由测试承担：合同测试（8 条）、核心契约（30 条）、治理（13 条）、持久化（12 条）。

## 12. 反模式

| 反模式 | 后果 | 正确做法 |
| :--- | :--- | :--- |
| 写 `store.$patch(...)` | 语法错误 | `store.patch(...)` |
| `store.totalChanged.connect(...)` | 永不触发 | 订阅 `total` 的叶子依赖 |
| 用 `blockSignals` 做批量提交 | QML 定格 | `patch()` |
| `class X(NovaStore, Mixin)` | 属性全丢 | 单继承；mixin 改组合 |
| `class Admin(UserStore)` 加字段 | 新字段不入属性 | 组合两个 store |
| `self.items.append(x)` | computed 不失效 | `self.items = [*self.items, x]` |
| 在 `subscribe` 里改别的 store | 循环通知 | 调目标 store 的 `action` |
| `dispose()` 后不清 contextProperty | 绑定访问已析构对象 | 置 `None` 或销毁引擎 |
| 把行数据放进 store | 双真相 | 行归 Model，视图态归 store |
| 用 `store.state["x"] = v` 改状态 | 改的是快照，不动 store | `store.patch(x=v)` |

## 13. 已知限制（不做的）

| 不做 | 原因 |
| :--- | :--- |
| Setup Store | 与声明式 state 冲突，`reset` 无语义 |
| 时间旅行调试 | 需全量快照链，成本与用途不匹配 |
| getter 传参 | 无缓存语义，易误用；参数化查询走 action + 属性承载结果 |
| 自动重建持久化对象引用 | `after_hydrate` 是调用方责任 |
| 通知超限自动降级为聚合模式 | 合并通知会丢字段级依赖，比掉帧更坏；只告警不降级 |
| 自动改写 Pinia 源码 | 见 `STORE_MIGRATION.md`：options/setup 语法差异大，自动产出不可信 |
