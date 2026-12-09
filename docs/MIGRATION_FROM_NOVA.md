# pyside-orbit · 从 pyside-nova 的迁移（0.2.0 · 2026-12-09）

> 覆盖两批：T56 的 13 个提升组合壳（`Nova.Composite.LayoutShell`）+ T58 的 1 个提升控件
> `NovaDataGrid`（`Nova.Controls`）。
>
> **0.3.0 追加（非迁入）**：`NovaSegmented`「三象」分段选择器为本库**自研新增**
> （`Controls/NovaSegmented.qml`），不在本文迁移范畴 —— 它填补 Quasar 没有的
> segmented control 形态，与纯对标的 pyside-nova 互不越界。故本库现为 **15 类型**。

## 定位分工

- **pyside-nova** → 纯粹对标 Quasar Framework 的 QML 组件库（Controls / Behaviors / Services / Design + 通用布局原语）。
- **pyside-orbit** → 提升库（Prescient 层）：收纳 Quasar 对标范畴之外的自研组合壳 / AI 智能工作台 / 意图轨道 / 孵化器 / Kiosk / 智慧工厂舞台。
- 工作中心自 0.2.0 起转向 orbit；nova 保留底层令牌与原子组件（orbit 依赖 nova）。

## 迁移了什么（13 项，模块 `Nova.Orbit`）

| 分类 | 组件 |
|---|---|
| 独立页壳 / 多端根壳（4） | NovaSetupWizard · NovaDesktop · NovaMobile · NovaFlexLayout |
| AI 对话 / 智能组合根（5） | NovaChat · NovaAgent · NovaDE · NovaCopilot · NovaAIReport |
| 自研概念工作台（4） | NovaOrbit · NovaIncubator · NovaKiosk · NovaSmart |

**未迁移（留 nova）**：
- 10 个通用布局原语（Sidebar / TopNavigation / DualSide / TabShell / ThreeColumn / Compare / CardGrid / Modal / DrawerPanel / BlankPage）—— T29 已上移 Composite/，属 Quasar Layout 对标本体。
- NovaWindow / NovaMediaPlayer —— 1.18.0 对标 Quasar 官方应用扩展（QWindow / QMediaPlayer），属"App Extensions"，按伙伴裁定留 nova。

## 用法

```python
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from pyside_orbit import init_orbit

app = QGuiApplication([])
engine = QQmlApplicationEngine()
init_orbit(engine)          # 自动 init_nova（底层令牌/原子/图标资源）+ 注册 Nova.Orbit
engine.load("main.qml")
```

```qml
import QtQuick
import Nova.Orbit 1.0

NovaAgent {
    // 向槽位注入业务内容；壳只托管布局与折叠意图，不读写注入内容状态
}
```

## 兼容性与边界

- **nova 侧老 import 零破坏**：`import Nova.Composite.LayoutShell 1.0` + `NovaAgent {}` 等 13 个类型名保留，nova 侧为薄转发壳（`Orbit.<T>` 继承），公共成员签名零漂移（nova 冻结面 175 类型指纹 `86e9e6c9ec4a09c0` 不变）。
- **依赖**：nova 侧薄壳需安装 orbit 才能解析 `Nova.Orbit`；建议 `pip install "pyside-nova[orbit]"`。仅用 nova 通用布局原语者不受影响。
- **内部耦合整组迁移**：NovaDE→NovaAgent、NovaCopilot→NovaAgent+NovaDE、NovaOrbit→NovaChat，四者不可拆散单独使用。
- **图标资源**：13 个组件引用 `qrc:/icons/app-*`，随组件一并迁入本库 `resources.qrc`（T55），由 `init_orbit` 注册；nova 侧同名资源已删净并留零残影测试（`pyside-nova/tests/test_app_icons.py`）。
- **a11y**：13 项均为 decorative 布局骨架（语义由注入槽位承担），门禁 `scripts/check_a11y.py` 13/13。
- **发布边界**：本轮为本地实现（版本 0.2.0）；commit / tag / PyPI 上传须 CSA 明示。

## 门禁

```bash
py scripts/check_all.py          # 结构 + 依赖边界 + 内部耦合 + a11y + 冻结面 + 11 demo 契约，36 项全绿
py scripts/verify_demos.py       # 11 个独立 demo 逐子进程离屏实例化（坑位 49 隔离），11/11
py scripts/audit_showcase.py --all   # 11 项三态装配态出图 → docs/screenshots/
py scripts/gen_api_freeze.py     # 生成 api/orbit-api-0.2.0.json（指纹 1b91f7722a9e494d，13 类型）
py scripts/gen_api_freeze.py --check
```

## 演示程序（T56 迁入 11 个）

13 个提升组合壳里 11 个有独立成品级 demo（`NovaKiosk` / `NovaSmart` 无独立 demo）：

| demo | 组件 | 看点 |
|---|---|---|
| `setup_wizard` | NovaSetupWizard | 三步向导 · 模板/模块/确认 |
| `desktop` | NovaDesktop | 五槽桌面根壳 · 菜单/工具栏/状态栏 |
| `mobile` | NovaMobile | 移动端根壳 · 抽屉导航 |
| `flex_layout` | NovaFlexLayout | 分栏网格 · 列数钳制 |
| `chat` | NovaChat | 六槽多轨对话 · 真实气泡 |
| `agent` | NovaAgent | 智能体工作台 · 六槽注入 |
| `de` | NovaDE | 数据工程工作台 |
| `copilot` | NovaCopilot | 副驾组合根 · 三态开关 |
| `ai_report` | NovaAIReport | 七槽 + 真实 `NovaDataGrid` 管道（`data.py` / `pipeline.py`） |
| `orbit` | NovaOrbit | 意图轨道呈现层 |
| `incubator` | NovaIncubator | R1~R5 五套配方 · 封版证书 |

```bash
cd pyside-orbit
python examples/layout_shell/desktop/run.py     # 单个 demo
python scripts/verify_demos.py                  # 全部 11 个门禁
```

迁移口径：`init_nova`→`init_orbit`、`import Nova.Composite.LayoutShell`→`import Nova.Orbit`、应用名 `nova-demo-*`→`orbit-demo-*`；
`ai_report` 的 `REPO_ROOT` 探测哨兵由 `pyside_nova` 改 `pyside_orbit`。

## 独立画廊（T57 拆入 13 页）

`examples/gallery/layout_shells.qml` + `layout_shells.py`：13 个提升组合壳逐项真实预览，
左侧导航切页、右侧调参面板（折叠 / 显示栏 / 面板尺寸）、明暗一键切换。
`NovaKiosk` / `NovaSmart` 在本库**首次**获得独立预览页（nova 侧旧画廊只到 11 项）。

```bash
python examples/gallery/layout_shells.py     # 直接看
python scripts/verify_gallery.py             # 13 页逐页离屏实例化（每页独立子进程，坑位 49 隔离）
```

分工：nova `examples/gallery/layout_shells.qml` 只留 10 个布局原语（Quasar Layout 对标），
本库管 13 个提升组合壳；两侧都不再混装对方组件。

NovaKiosk / NovaSmart 两页实拍（1180×780 离屏出图，窄窗下自动收轨）：

| NovaKiosk（第 12 页） | NovaSmart（第 13 页） |
|---|---|
| ![NovaKiosk](screenshots/gallery_kiosk.png) | ![NovaSmart](screenshots/gallery_smart.png) |

## 提升控件（T58 迁入 1 项：NovaDataGrid）

| 部分 | pyside-nova（迁出后） | pyside-orbit（现址） |
|---|---|---|
| QML | 转发壳已删（nova 1.19.0 / T69）；`Nova.Controls` 不再导出 `NovaDataGrid` | `qml/Nova/Orbit/Controls/NovaDataGrid.qml`（1974 行，唯一物理实现） |
| Python | 转发 shim 已删（nova 1.19.0 / T69） | `pyside_orbit/datagrid/`（`model.py` 460 / `proxy.py` 921 行） |
| demo | `examples/controls/datagrid_demo/` 已退场 | `examples/controls/datagrid_demo/`（`run.py`） |

**为什么迁**：NovaDataGrid = TableView 真虚拟化 + Python `QAbstractTableModel` 管道 + 列级委托 /
内联编辑 / 展开行 / 分组树 / Grid 视图，属提升控件，超出 Quasar 对标范畴。

**用法（写法差异，务必注意）**：nova 1.19.0 / T69 起转发壳已退场，`Nova.Controls` 不再有同名类型，因此**同一文件同时裸 import
`Nova.Controls` 与 `Nova.Orbit` 时 `NovaDataGrid` 也不会再歧义**；同文件仍建议用限定名明示来源：

```qml
import Nova.Controls          // 原子组件（NovaBtn / NovaChip …）
import Nova.Orbit as Orbit    // 提升组件
Orbit.NovaDataGrid { width: 900; height: 420; title: "槽位监控" }
```

```python
from pyside_orbit import init_orbit          # 启动入口（内部自动 init_nova 底层）
from pyside_orbit.datagrid import (          # nova 侧 pyside_nova.datagrid 已删，唯一实现在此
    NovaDataGridColumn, NovaDataGridModel, NovaDataGridFilterProxy,
    NovaDataGridPagedProxy, NovaDataGridPagination,
)
```

**零破坏**：nova qmldir 仍导出该类型、冻结面 175 类型 / `86e9e6c9ec4a09c0` 零漂移；
本库冻结面 14 类型 / `da2ca8ecf8f5fb23`。

**演示与门禁**：

```bash
python examples/controls/datagrid_demo/run.py     # 4000 槽 / 11 列 / 80 页 / 高频 batchUpdate
python scripts/verify_demos.py datagrid           # 单跑（12 个 demo 之一）
python scripts/check_all.py                       # 43 项
```

## 物理分组（T60）

模块 URI 恒为 `Nova.Orbit`，子目录只是物理归档，`import` 写法不变：

```
src/pyside_orbit/qml/Nova/Orbit/
├── qmldir                    # 唯一 qmldir，14 类型全部在此导出
├── LayoutShell/              # 13 个提升组合壳
│   ├── NovaSetupWizard.qml  NovaDesktop.qml  NovaMobile.qml  NovaFlexLayout.qml
│   ├── NovaChat.qml  NovaAgent.qml  NovaDE.qml  NovaCopilot.qml  NovaAIReport.qml
│   └── NovaOrbit.qml  NovaIncubator.qml  NovaKiosk.qml  NovaSmart.qml
└── Controls/                 # 1 个提升控件
    └── NovaDataGrid.qml
```

与 nova 的 `Composite/` 同构：壳归 `LayoutShell/`、数据控件归 `Controls/`。
工具链（`check_all` / `check_a11y` / `gen_api_freeze`）一律从 qmldir 解析真实路径，
禁止按 `Orbit/<类型名>.qml` 猜——猜法在拆目录后必然落空。
