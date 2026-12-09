# pyside-orbit 🌟

> **基于 PySide6 和 QML 打造的炫酷桌面级应用框架。**

[English](https://github.com/eagleye-china/pyside-orbit/blob/main/README.md) | **简体中文**

[![PyPI version](https://img.shields.io/pypi/v/pyside-orbit?color=blue&label=PyPI)](https://pypi.org/project/pyside-orbit/)
[![Python Version](https://img.shields.io/pypi/pyversions/pyside-orbit)](https://pypi.org/project/pyside-orbit/)
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/eagleye-china/pyside-orbit/blob/main/LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/eagleye-china/pyside-orbit?style=social)](https://github.com/eagleye-china/pyside-orbit)

## 🤔 为什么选择 pyside-orbit？

- 🚀 **极致性能**:基于原生 PySide6 和 QML，拒绝笨重的 WebView。
- 🎨 **顶级颜值**:原生暗黑模式，丝滑动画，像素级布局。

## 📦 安装

```bash
pip install pyside-orbit          # 运行环境：Python ≥ 3.10 · PySide6 ≥ 6.12.0

> 开发与 CI 验证版本：**PySide6 6.12.1**（6.12 LTS 首个 patch）；最低兼容地板仍为 `PySide6>=6.12.0`。详见 [版本验证矩阵](docs/QT_COMPATIBILITY.md)。
```

## 🖼 演示与画廊

15 个导出类型（13 提升组合壳 + 2 提升控件）：组合壳各有独立预览页与可运行 demo；提升控件
`NovaDataGrid` 由独立大数据量 demo 展示（T58 自 pyside-nova 迁入，另有 Python 数据层
`pyside_orbit.datagrid`）；0.3.0 起新增 `NovaSegmented`「三象」分段选择器（N 档互斥切换，
单轨道 + 单滑块平滑滑动，keyboard / a11y 齐备）：

```bash
python examples/gallery/layout_shells.py               # 13 项组合壳画廊：逐项预览 + 调参面板 + 明暗切换
python examples/layout_shell/desktop/run.py            # 单个成品级 demo（组合壳 11 个）
python examples/controls/datagrid_demo/run.py          # NovaDataGrid 演示（4000 槽 / 真实虚拟化）
python scripts/verify_demos.py                         # 12 个 demo 逐子进程离屏实例化
python scripts/verify_gallery.py                       # 13 页逐页离屏实例化
```

## 🏛 企业级旗舰栈（0.3.0+）

六个分层 Python 包，把"能跑"推到"能扛生产"。每层只做一件事，依赖方向由 AST 测试守，
不靠文档里的口号。

```
QML 视图  →  bridge/   只编排：校验 → 派发 → 回灌
             workers/  唯一知道线程的地方
             models/   Qt 模型；只依赖 PySide6，完全不认识数据库
             repositories/  唯一写 SQL 的地方
             db/       唯一知道连接串的地方
             runtime/  崩溃钩子 + 诊断快照
```

```python
from pyside_orbit.db import NovaDatabase, NovaMigration
from pyside_orbit.repositories import NovaRepository, NovaAuditRepository
from pyside_orbit.bridge import NovaEntityFacade, NovaField, NovaValidator

db = NovaDatabase.sqlite("data/app.db")          # 零第三方依赖
db.migrate([NovaMigration(1, "建任务表", statements=[DDL])])
repo = NovaRepository(db, "task", columns=("title", "done"),
                      audit=NovaAuditRepository(db).ensure())
facade = NovaEntityFacade(db, repo, columns=("title", "done"), page_size=100,
                          validator=NovaValidator([NovaField("title", str, required=True)]))
facade.bootstrap()
```

- **默认零依赖**：SQLite 走标准库 `sqlite3`（WAL + 每线程连接 + `BEGIN IMMEDIATE`）；
  要连 PostgreSQL / MySQL 时装 `pyside-orbit[db]` —— **改一个 URL，`db/` 以上一行不动**。
- **不用 Alembic 的迁移**：一个列表 + 一行调用；一版一事务、失败整版回滚不记账、
  `ensure_column` 幂等、支持 SQLite 表重建。
- **字段级批量提交**：FireDAC `CachedUpdates` 语义 —— 改一个单元格记 `(基线, 新值)`，
  保存时只发变化列，同列集合并成一次 `executemany`。
- **审计与业务同事务**：单条与批量走同一套写入口，改动回滚则审计也回滚 ——
  **审计不会记录没发生的事**。
- **三钩子崩溃兜底**：`sys` + `threading` + Qt 消息处理器。`sys.excepthook` 单独用
  看不到工作线程的异常，而 `QThreadPool` 三个钩子都收不到。

完整方案（含对常见蓝图的三处修正与实测数字）：
[`docs/ENTERPRISE_STACK.md`](docs/ENTERPRISE_STACK.md)。
可运行端到端示例：`python examples/enterprise/taskboard/run.py`。

## 🗂 视图态 store（0.4.0+）

`pyside_orbit.store` 把 Qt 的响应式收进一个**有边界、有守卫、有诊断**的写入口，契约对齐
Pinia（Option Store）：**9 项语义等价、2 项明确不等价**（Setup Store 与 `$` 命名）。

```python
from pyside_orbit.store import NovaStore, action, computed, store

@store("cart")
class CartStore(NovaStore):
    def __init__(self) -> None:
        super().__init__()                       # 必须
        self.items: list = []
        self.tax_rate: float = 0.06

    @computed("items", "tax_rate")               # 依赖写叶子；写 computed 也会被摊平
    def total(self) -> float:
        return sum(self.items) * (1 + self.tax_rate)

    @action                                      # 唯一受控写入口
    def add(self, price: float) -> None:
        self.patch(items=[*self.items, price])
```

```qml
Text { text: "合计 ¥" + cart.total.toFixed(2) }   // 自动刷新
```

定位是**视图态 / 会话态**：行数据归 `NovaRecordModel`，不进 store（两套真相是这类架构的
头号翻车点）。六条实测坑 —— computed 的 `xxxChanged` 不触发、链式 computed 静默过期、
`blockSignals` 让 QML 绑定定格、跨线程写静默成功、动态加字段静默失效、双装饰丢字段 ——
全部由 [`tests/test_qtqmlfeatures_contract.py`](tests/test_qtqmlfeatures_contract.py) 锁死，
Qt 升级先跑它。

要求 **PySide6 ≥ 6.12.0**（`QtQmlFeatures` 自 6.12 起提供）。
契约与反模式：[`docs/STORE.md`](docs/STORE.md) · 迁移对照：[`docs/STORE_MIGRATION.md`](docs/STORE_MIGRATION.md) ·
示例：`python examples/store/cart/run.py`

## 📜 开源协议

MIT License。

<p align="center"><sub>如果这个项目帮到你，欢迎 <a href="https://ifdian.net/a/eagleye168600">请我喝杯咖啡</a> ☕ —— 完全自愿，不设任何回报。</sub></p>

