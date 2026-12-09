# 购物车 demo · NovaStore 最小闭环

```bash
python examples/store/cart/run.py
QT_QPA_PLATFORM=offscreen python examples/store/cart/verify_offscreen.py
```

演示三件事：

1. **声明即注册**：`items` / `tax_rate` 在 `__init__` 里赋值即成为 Q_PROPERTY；
2. **链式 computed 摊平**：`total` 依赖 `subtotal`，`subtotal` 依赖 `items` —— 改 `items` 后两者都刷新；
3. **QML 绑定直连**：`cart.total` 不需要中转层，`patch` 后派生值同步更新（demo 自检会验）。

| 文件 | 作用 |
| :--- | :--- |
| `store.py` | `CartStore`：state + 两个 computed + 两个 action |
| `main.qml` | 页面：输入框 / 列表 / 合计 / 重置 |
| `run.py` | 桌面入口（`init_orbit` + `contextProperty`） |
| `verify_offscreen.py` | 离屏自检：6 条判据，含「patch 后 computed 绑定必须刷新」 |

反例对照：把 `self.patch(items=[*self.items, price])` 换成 `self.items.append(price)`，
列表会变而合计不变 —— computed 的缓存以「写」为单位失效，原地改不算写。
