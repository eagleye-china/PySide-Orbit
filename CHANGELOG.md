# Changelog
所有版本变更记录，遵循 [Semantic Versioning](https://semver.org/) 规范。

## [Unreleased] — 12-10 20:5x · NovaSegmented 选中段文字遮挡回归修复（零冻结面漂移）

> 伙伴截图实证：三象切换器选中段（亮色）**白字被白色滑块盖住**。伙伴同时要求「hover 断链的都补上」，本轮做全库 id 级审计 + 本仓回归修复。

### 🐛 Fixed（z 三层定稿）
- **根因**：19:5x 补 Neon 时按「主体 `z:1` + 前景 `z:2`」升了 `thumb`，却漏把文字层 `segRow` 抬上来（默认 `z:0`）；MEMORY 记过的 **z 分层坑在 segmented 复发** —— 主体提 z 后须顺查所有锚定其上的前景子元素一并提 z。
- **修法**：明确三层 **辉光 `z:0` < 滑块 `z:1` < 文字/图标 `segRow z:2`**；辉光只在滑块四周透出、不外溢，选中段文字压在滑块之上。hit-free hover 探测层 `hoverMa`（`acceptedButtons: Qt.NoButton`、`z:10`）保持只探 hover 不吞 `NovaBtn` 点击/键盘契约。
- **账实说明**：该 z 三层修复**已在 HEAD 中**（会话间既成事实，orbit 工作树干净），本轮为幂等重写并按事实补账，不虚报为新提交。

### ✅ 验证
- 亮 / 深空 / 暗三档右上角特写截图（`output/crop_toggle_demo*.png`）逐张 `ViewImage` 目检：「亮色」「深空」「暗色」三段选中文字完整清晰、滑块未盖字、辉光不外溢。
- 全库 hover id 级审计后断链归零（本仓 5 件 Neon 之一；nova 仓剩余 `NovaChip` 已补，详见 `pyside-nova/CHANGELOG.md` 同日段）；`NovaMenu` 误判改动已回退零 diff。
- orbit `check_all` **58/58** · 冻结面 **15 类型零漂移** · 改动文件 qmllint **0 error、warning 与 HEAD 基线相等（零新增）** · `verify_offscreen.py` PASS（Qt 0/0/0）。零 commit/push/tag/PyPI。

## [Unreleased] — 12-10 19:5x · NovaSegmented hover Neon 辉光（零冻结面漂移）

> 伙伴两问触发全库 hover 审计：Neon 此前只落在 nova 仓的 `NovaToggle`/`NovaCheckbox`/`NovaRadio`，跨仓的 `NovaSegmented`（三象切换器）作为同族离散选择控件漏了——命中区是 `opacity:0` 的 NovaBtn、滑块纯 `Rectangle`，hover 零可见反馈。补齐。

### ✨ Improved
- `NovaSegmented.qml`：加私有 `readonly bool _hovered`（透明 `hoverMa`：`acceptedButtons:Qt.NoButton` 只探 hover、不吞 NovaBtn 点击/键盘契约，`z:10`），滑块加 **Neon 三层同心柔光**——内→外 alpha `.24/.13/.07`、按 `_thumbD×3.0`、三层 `100%/74%/50%`、400ms `Easing.OutQuart` + scale `.7→1`、静态全隐；thumb `z:1` 压在辉光之上。与 nova 仓三件语言统一。
- **零漂移**：`_` 私有不进冻结面（orbit 15 类型），零新增公开成员。

### ✅ 验证
- 离屏 QTest 真 `mouseMove`：`_hovered=False→True→False`、辉光 alpha `[]→[0.07,0.13,0.24]→[]`（硬取证）+ 亮色截图目检（辉光不遮文字）；orbit `check_all` **58/58** · qmllint 0 error、warning 与基线一致零新增。零 commit/push/tag/PyPI。

## [0.1.0] - 2026-12-04
### ✨ Features
- 初始版本发布，搭建完整的企业级工程骨架。
- 完成 PyPI 和 GitHub 的发版流水线配置。

## [0.2.0] - 2026-12-09
### ✨ Features
- 定位为 pyside-nova 的「提升库」：新增 QML 模块 `Nova.Orbit`，从 pyside-nova 的 LayoutShell 跨库迁入 13 个自研提升组合壳（SetupWizard/Desktop/Mobile/FlexLayout/Chat/Agent/DE/Copilot/AIReport/Orbit/Incubator/Kiosk/Smart），共 4335 行 QML。
- 新增 `init_orbit(engine)` 一行接入：自动 `init_nova` 底层 + 注册 Nova.Orbit 导入路径。
- 新增冻结链（api/orbit-api-0.2.0.json，13 类型，指纹 `1b91f7722a9e494d`）、a11y 门禁（13/13）、总门禁 check_all.py（25 项）。
  - **T56（12-09）演示程序 + 测试随迁**：13 组件的 11 个独立 demo（setup_wizard/desktop/mobile/flex_layout/chat/agent/de/copilot/ai_report/orbit/incubator）从 pyside-nova `examples/layout_shell/` 整体迁入 `examples/layout_shell/`，`init_nova`→`init_orbit`、`import Nova.Composite.LayoutShell`→`import Nova.Orbit`、ai_report 的 `REPO_ROOT` 哨兵改指向本库；3 个测试随迁（`test_demo_window_icons` / `test_shell_app_icons` / `test_ai_report_signature`），`test_app_icons` 13 枚应用图标契约归本库（3 枚品牌徽标仍留 nova）。
  - 新增 `scripts/verify_demos.py`：11 个 demo **逐个子进程**离屏实例化（坑位 49 隔离），三道判据（`main()` rc=0 / 有根对象 / Qt 消息流无 QML 级错误），**11/11 PASS**。
  - 新增 `scripts/audit_showcase.py`（自 nova 迁入并改接 `init_orbit`）：11 项三态装配态出图，**33/33 张全 PASS**（浅/深/变体态，`docs/screenshots/`）。
  - `scripts/check_all.py` 25 → **36 项**：新增 11 条 demo 结构契约（run.py 接 orbit / main.qml 走 Nova.Orbit / 不再引 nova LayoutShell）。
  - **T57（12-09）独立画廊 13 页**：新建 `examples/gallery/layout_shells.{qml,py}`，13 个提升组合壳逐页预览 + 调参面板 + 明暗切换；`NovaKiosk` / `NovaSmart` 首次获得独立页（nova 侧旧画廊只到 11 项）。nova 侧同名画廊同步收为 10 个布局原语页，两侧不再混装。
  - 新增画廊截图 `docs/screenshots/gallery_kiosk.png` / `gallery_smart.png`（离屏出图 1180×780，已在 `docs/MIGRATION_FROM_NOVA.md` 引用）。
  - 新增 `scripts/verify_gallery.py`：**逐页独立子进程**离屏实例化（坑位 49 隔离），判据 = 子进程 rc=0 / 预览 Loader `item` 非空 / Qt 消息流无 QML 级错误，**13/13 PASS**。
  - `scripts/check_all.py` 36 → **41 项**：新增 5 条画廊契约（文件齐备 / 页名集合=qmldir 导出集 / 页组件 13 / import 走 `Nova.Orbit` / 入口接 `init_orbit`）。
- **T58（12-09）提升控件 NovaDataGrid 迁入**：QML 真身 `Nova/Orbit/Controls/NovaDataGrid.qml`（1974 行，自 nova `Nova.Controls` 逐字迁入；T60 起物理归 Controls/）+ Python 数据层 `pyside_orbit/datagrid/`（model 460 / proxy 921 行）+ 演示工程 `examples/controls/datagrid_demo/`（`main.py`→`run.py`，`init_orbit` + `Orbit.NovaDataGrid`）；nova 侧同名薄转发壳与 `pyside_nova.datagrid` shim 保老 import 零破坏。qmldir / 冻结面 **14 类型 / `da2ca8ecf8f5fb23`**（顺带修 `gen_api_freeze.PROP_RE` 只认三段致全库 props 空表的存量缺陷）；`check_all` **43/43**（+datagrid demo 契约、依赖边界放行 QtQuick.Controls/Layouts/QtQml.Models）、`check_a11y` 增 interactive 分支 **14/14**、`verify_demos` 增 `DEMO_ROOTS` 映射 **12/12**、`verify_gallery` **13/13**、pytest **34 passed**（新增 `test_datagrid_data_layer.py`）。
- **T60（12-09）物理分组 + 冻结面路径口径修正**：14 类型物理分 `LayoutShell/`（13 提升组合壳）与 `Controls/`（NovaDataGrid），模块 URI 恒为 `Nova.Orbit`、`import` 写法不变（qmldir 头补「概念域 ≠ 物理目录 ≠ 模块 URI」注记）。qmldir 路径全部带子目录前缀，冻结面 `file` 字段随之变为 `Nova/Orbit/LayoutShell/X.qml` / `Nova/Orbit/Controls/NovaDataGrid.qml`，**指纹 `da2ca8ecf8f5fb23` → `16785bc2fe8316d0`**（14 类型 / 全部成员签名逐字不变）。工具链适配：`check_all` 改 `rglob` + `qml_map()`（qmldir 为唯一事实源，禁止按 `<类型名>.qml` 猜路径）并新增「物理分组 LayoutShell=13 / Controls=1」「qmldir 路径全存在」断言 → **46/46**；`tests/test_ai_report_signature.py` / `test_shell_app_icons.py` 的 `SHELLS` 常量加 `LayoutShell`；`test_datagrid_data_layer.py` 改断言 `Controls/NovaDataGrid.qml`。同步：nova 侧 `NovaWindow` / `NovaMediaPlayer` 上移 `Composite/` 父目录（nova 侧另有 T60 记账），nova 的 `audit_ceiling` / `check_a11y` / `gen_apidocs` / `gen_api_freeze` 四处「按名拼 orbit 路径」全部改为查本库 qmldir（否则拆目录后静默回退转发壳、成员表被洗成 0）。pytest **34 passed** · `verify_gallery` **13/13** · `verify_demos` **12/12**。

### 📋 Notes
- 边界：NovaWindow / NovaMediaPlayer（App Extensions 对标 QWindow/QMediaPlayer）留 nova；10 个通用布局原语留 nova。伙伴裁定。
- T58 边界：NovaDataGrid 属提升控件（真虚拟化 + Python 管道），迁本库；组合壳画廊 `layout_shells`（13 页）不含它，预览由 `examples/controls/datagrid_demo/` 承载。
- nova 侧同名薄转发壳保老 import 零破坏、冻结面 175 类型零漂移；细节见 `docs/MIGRATION_FROM_NOVA.md`。
- **T56 验收**：check_all **41/41**、pytest 25 passed、verify_demos **11/11**、三态出图 **33/33**。
- **T57 验收**：check_all **41/41**、pytest **25 passed**、verify_gallery **13/13**、verify_demos **11/11**（本轮复跑）；三态出图 33/33 为 T56 基线，本轮未重出。
- **T58 验收**：check_all **43/43**、pytest **34 passed**、verify_demos **12/12**（含 datagrid）、verify_gallery **13/13**（组合壳画廊不受影响）；冻结面 14 类型 / `da2ca8ecf8f5fb23`。
- **T60 验收**：check_all **46/46**、pytest **34 passed**、verify_gallery **13/13**、verify_demos **12/12**；冻结面 14 类型 / `16785bc2fe8316d0`（物理分组后重签，公共面零变化）。
- 挂账（须伙伴定）：pyproject `version = "1.18.0"`（nova 模板残留）与 `__about__ 0.2.0`、元数据实测均不一致；`dependencies` 仍是 `pyside-nova>=2.0`，而 nova 现行为 1.18.0 —— 按伙伴「改成 >=1.18，先别动 pyproject」暂不动，故本库以 `pip install -e . --no-deps` 接入本机验证。**（T65 已落定：`version=0.3.0`、`pyside-nova>=1.18.0`，见下「发布口径」）**
- **T64 验收**：pytest **40 → 159 passed**（新增 121 项：db 25 / migrations 11 / repositories 22 / models 18 / workers 12 / facade 13 / runtime 11 / layering 9）；check_all **47 → 52/52**（新增旗舰栈 6 包齐备、公开面 `__all__`、`sqlite3` 只在 `db/`、方案文档、taskboard demo 五项）；check_a11y **15/15**；verify_demos **12/12**；verify_gallery **13/13**；taskboard 离屏 **5/5**；新增代码 `ruff check` 全净（存量不修）。
- 本轮为本地实现；commit / tag / PyPI 上传须 CSA 明示。

## [0.3.0] - 2026-12-09
### ✨ Features
- **新增 `NovaSegmented`「三象 / Trinity」分段选择器**（`Nova/Orbit/Controls/NovaSegmented.qml`）：单一轨道 + 单滑块 + N 段命中区，滑块随选中段平滑滑动（200 ms OutCubic）；受控值 `modelValue` + `valueChanged`，配套 `select()` / `clear()` 编程通道；`sm/md/lg` 三档尺寸、`dense` / `clearable` / `disable` / `readonly`，可换肤令牌 `tint` / `trackColor` / `thumbColor` / `textColor` / `activeTextColor`。
  - **为什么独立成件**：库内 `NovaToggle` 是 `NovaCheckbox` 的换装（bool 语义 + `indeterminate` 的「半选/未定」含义，thumb 只有 `x=3` / `trackW-thumbD-3` 两个落点，`Accessible.checked` 只有二值），无法表达「N 档之一」；`NovaBtnToggle` 是 N 个并列按钮，没有轨道与滑动滑块。分段条是第三种形态，故新建而非硬改。
  - **命名**：类名沿 Nova 组件命名链（对标业界 segmented control 术语）；旗舰名「三象」= 昼（light）/ 星（deepspace）/ 夜（dark）三象归一，首个消费方是 nova-forge prescript 的三主题开关。
  - 零手搓交互：命中区复用 `Nova.Controls.NovaBtn`（flat / 透明 / 不参与焦点），键盘 ←→↑↓ / Space / Enter 由根节点统一处理，`NovaFocusRing` offset 2；a11y 单一 `Accessible.RadioButton` 语义，子按钮 `Accessible.ignored` 不重复上报。
  - 坑位 70 库侧兜底：`options` 归一化同时接受真 JS 数组与 `QVariantList`（读 `.length` 逐项取），宿主无需预转换。
- qmldir **14 → 15 类型**（`Controls/` 2 项）；冻结面新增 `api/orbit-api-0.3.0.json`（**15 类型 / 指纹 `c54327f50226c5a1`**）；`__about__` 0.2.0 → **0.3.0**（additive 公共类型升 minor、重签冻结面）。

### 🔧 Changed
- `scripts/check_all.py` **46 → 47 项**：`EXPECT` 增 `NovaSegmented`，并派生 `SHELLS`（13 组合壳）/ `CONTROLS`（2 提升控件）两个集合；项名与类型数一律由集合长度计算，「版本对齐」改为判「包版本 ↔ 冻结面 apiVersion 自洽」（不再硬编码 `0.2.0`），画廊两项改用 `SHELLS`。
- `scripts/check_a11y.py` **14 → 15**：`NovaSegmented` 登记为 interactive（`RadioButton`，可读名取 `a11yLabel` → 当前段 label）。
- `tests/test_datagrid_data_layer.py`：qmldir 导出与冻结面断言 14 → 15，并补 `NovaSegmented 1.0 Controls/NovaSegmented.qml` 契约；qml 侧仍保持 `LayoutShell/` 13 项。

### 🏛 Enterprise Stack（T64 · 2026-12-09）

> 把"PySide6 + QML 企业级旗舰版"从一份蓝图落成库内六个可发布、可测试、可守门的包。
> 方案法源：`docs/ENTERPRISE_STACK.md`。

- **新增六层 Python 包**（`src/pyside_orbit/`，依赖方向单向，`tests/test_enterprise_layering.py` 用 AST 守）：
  - `db/`（唯一知道连接串）：`NovaDatabaseConfig` / `NovaDriver` 协议 / `NovaSqliteDriver`（标准库 sqlite3，WAL + 每线程连接 + `BEGIN IMMEDIATE` + SAVEPOINT）/ `NovaSqlAlchemyDriver`（可选后端，懒导入 + 带词法保护的 `?`→`%s` 转换）/ `NovaDatabase` + `NovaUnitOfWork`（事务边界 + after_commit/-rollback 回调）/ `NovaMigrator`（版本化迁移：一版一事务、失败整版回滚不记账、`ensure_column` / `ensure_index` / `rebuild_table`）/ `NovaPendingStore`（未提交改动落盘）/ 异常族。
  - `repositories/`（唯一写 SQL）：`NovaRepository`（CRUD / 分页 `NovaPage` / 字段级 `apply_delta` / 标识符白名单 / 参数化 / `delete_many` 分块）+ `NovaAuditRepository`（append-only 台账，只记变化字段，与业务同事务）。
  - `models/`（只依赖 PySide6）：`NovaRecordModel`（`canFetchMore`/`fetchMore` 异步分页状态机 + 单行 `dataChanged` + `editStatus` 角色 + `applyDraft` 草稿重放）+ `NovaDeltaSet`（三集合 + 基线比对 + 撤销新增语义 + `to_payload`/`from_payload`）。
  - `workers/`（唯一知道线程）：`NovaTask`/`NovaTaskSignals`/`NovaTaskPool`（异常必回传 `NovaTaskError`、Runnable 引用自持、任务收尾释放线程连接、队列上限、`task` 注入、协作式取消）+ `run_in_uow`（事务在工作线程内开启与提交）。
  - `bridge/`（只编排）：`NovaEntityFacade`（`records`/`busy`/`dirtyCount`/`statusText` + `bootstrap`/`loadMore`/`setField`/`appendRow`/`removeRow`/`commitAll`/`cancelAll`/`saveDraft`/`restoreDraft`/`auditHistory`）+ `NovaValidator`/`NovaField`（Pydantic 或零依赖双后端，结构化错误码，`validate` 与 `check_value` 两种严格度）。
  - `runtime/`：`install_crash_guard`（sys + threading + Qt 三钩子 + 滚动日志 + `on_error` 回调）+ `diagnostics()` 环境快照。
- **对常见蓝图的三处修正**（详见方案 §2）：Alembic → 自带迁移器（零依赖 + 一行接入，避免 `env.py` 三处手改漏一处即崩）；SQLAlchemy 从硬依赖 → 可选后端 `[db]`（默认路径零第三方依赖，"换库只改 URL"承诺不变）；`sys.excepthook` → 三钩子 + 任务内 try（`QThreadPool` 三个钩子一个都收不到）。
- **审计全覆盖修正**：单条 `insert/update/delete/delete_many` 与 `apply_delta` 统一走私有 `_insert/_update/_delete`，"所有写操作都留痕"成立；`clear` 记范围审计，`insert_many` 记汇总审计。
- **新增演示** `examples/enterprise/taskboard/`（800 条工单 / 50 条一页 / 三态标记 / 审计 / 草稿 / 三象主题切换）+ `verify_offscreen.py`（**6/6 PASS**，0 条坏 Qt 消息；出图 `taskboard_deepspace.png` / `taskboard_light.png`）。
- **自检脚本时序修正（抓图抢跑）**：`verify_offscreen.py` 原来用「空转 `processEvents` N 次」等抓图与主题切换，而空转**不推进时间**——`Behavior on color`（160 ms）没走完就出图，深色图里分段条轨道残留亮色底、滑块停在过渡中间值（看着像配色缺陷，实为抓图时序 bug）。改为真事件循环 `settle(400 ms)` 等动画收尾、`grabToImage().ready` 真等（3 s 兜底），并新增判据「图里轨道/滑块像素 == 控件当下 `trackColor`/`thumbColor`，且两档主题轨道色不同」；顺带把提交对账里一行没用上的查询改成真断言（`WO-000800` 的 `priority` 必须落库为 2）。
- **新增文档** `docs/ENTERPRISE_STACK.md`：六层分工、三处修正、FireDAC 五哲学对照、实测性能（10 万行导入 175 ms / 首屏分页 0.35 ms / 100 行字段级提交 0.32 ms）、五分钟接入、分层铁律。
- `pyproject.toml` 增 `[project.optional-dependencies]`（`db` / `validation` / `dev`）；`version` 与 `dependencies` 字面**未动**（按 11:1x「先别动 pyproject」挂账）。
- `src/pyside_orbit/__init__.py` 增 `ENTERPRISE_LAYERS` 常量（只列名不 import，保持纯 QML 用法的零成本）；`ORBIT_CONTROLS` 补齐 `NovaSegmented`。
- 两份 README 增「企业级旗舰栈」章节。

### 🚀 发布口径（T65 · 2026-12-09 14:3x）

> 伙伴明示「pyside-orbit 升版本号，我发布」。本轮只做升版与打包校验；commit / tag / PyPI 上传仍由伙伴执行。
>
> **版本跳跃说明**：PyPI 上 `pyside-orbit` 现有版本为 **0.1.0**（0.2.0 从未上传）。本次发布 **0.1.0 → 0.3.0**，0.2.0 段的全部内容（13 组合壳迁入 + NovaDataGrid + 画廊/演示/门禁体系）随 0.3.0 一并生效，故下游看不到 0.2.0 属预期。

- **版本三方对齐**：`pyproject.toml` 的 `version` 1.18.0（nova 模板残留）→ **0.3.0**，与 `__about__.py 0.3.0`、`api/orbit-api-0.3.0.json` 一致；重装 editable 后 `importlib.metadata.version('pyside-orbit') == 0.3.0`（此前元数据报 1.18.0，属账实不符）。
- **底层依赖落定**：`dependencies` 的 `pyside-nova>=2.0` → **`>=1.18.0`**。依据：PyPI 上 `pyside-nova` 最新为 1.18.0（`pip index versions` 实测，无 2.0），`>=2.0` 会让 `pip install pyside-orbit` 直接解析失败；与伙伴历次口径「orbit 依 nova>=1.18」一致。
- **打包缺陷修正（发版拦路）**：`[tool.setuptools.package-data]` 原写 `qml/Nova/Orbit/*`，**不递归** —— 只捞到同级 `qmldir`，13 个组合壳与 2 个提升控件都在 `LayoutShell/`、`Controls/` 两层之下，打出的 wheel 里**组件 QML 全缺**（源码树、demo、画廊全正常，只有解包 wheel 才看得见）。改为 `qml/Nova/Orbit/*/*.qml` + 显式 `qmldir`；实测 wheel 内 QML 数 **1 → 16**。
- **门禁补项**：`scripts/check_all.py` **52 → 53 项**，新增「打包含嵌套 QML」配置级判据（零成本，防复发）。
- **发布前实测**：`python -m build` 出 `pyside_orbit-0.3.0-py3-none-any.whl` / `.tar.gz`；wheel 装到隔离目录后离屏冒烟 —— 从该目录载入、`init_orbit()` 成功、`import Nova.Orbit` 下 `NovaSegmented` 实例化 3 段且值随 `modelValue` 变化，`rootObjects=1`；METADATA 的 `Version: 0.3.0`、`Requires-Dist: pyside-nova>=1.18.0` 与三个 extra 均正确。
- **全量复核**：check_all **53/53 ALL GREEN**、pytest **159 passed**、verify_demos **12/12**、verify_gallery **13/13**、taskboard 离屏 **6/6**。

### 🔧 冻结面重签（T67 · 2026-12-09 15:1x · 工作树，未发布）

> 伙伴明示「先重冻 orbit 冻结面，把 `ro on:bool` 修掉」。这是 T66 落地 nova-idd 时
> 顺带查出的缺陷的收尾：冻结面本身脏，下游派生（L2 契约快照、跨库比对）就永远对不上。

- **缺陷**：`scripts/gen_api_freeze.members()` 是纯行级正则，**不问缩进层级**。QML 里
  `delegate: Item { readonly property bool on: ... }` 这类委托/内部作用域声明，从行级看
  与组件根属性一模一样，于是被当成对外公开面。全库实际污染 **28 项**：
  - `NovaSegmented`：`ro on:bool`（`NovaSegmented.qml:215` 的 `delegate` 内 `on`）；
  - `NovaDataGrid`：19 项委托属性（`ro colDef:var` 重复 4 次、`ro columnIndex:int` 重复 4 次、
    `slotData:var` ×2 等）与 8 个 `onXxxChanged()` 回调名（`onSelectionChanged` 等）。
- **修法**：与 `nova-idd/astscan.surface_qml` 同口径「**缩进定层**」—— 先剥注释（免得被注释掉的
  旧声明参与定层），再取本文件成员的最小缩进，只有缩进等于它的行才算组件级成员；产物按 `set`
  去重（旧实现会产出重复条目）。两套扫描器对 15 个类型的 token 集合已**逐项交叉验证相等**。
- **重签结果**：类型数仍 **15**，指纹 `c54327f50226c5a1` → **`644cf64d96dfb13b`**；
  `NovaDataGrid` 成员 80/17/23 → **61/17/15**，`NovaSegmented` props 15 → **14**。
- **门禁**：`check_all` **53 → 55 项**（新增「冻结面成员无重复」「冻结面 props 非空」两条产物级不变式，
  分别对应污染与 T58 正则失配两类缺陷）；新增 `tests/test_api_freeze_members.py` **7 项**回归
  （委托排除 / 顺序无关 / 注释不参与定层 / 块注释伪码 / 去重 / 真文件 / 产物与源一致），pytest **159 → 166**。
- **账实说明**：上方 T65 记的指纹 `c54327f50226c5a1` 是 **0.3.0 发布时的真值**（PyPI 上 0.3.0
  的 sdist 内仍是它），**不回改**；当前工作树已按修正后的生成器重签但**未发布**。
  下次发布前须先定版本口径：现 gate 判 `pkg == apiVersion`（等价于只允许 `X.Y.0` 发布），
  若要为这次修正发 patch，需先把判据放宽为「major.minor 相等」。
- **同病记录（不在本库范围）**：`pyside-nova` 的 `gen_apidocs.parse_qml` 同为行级不分层，
  其 `api/nova-api-*.json` 里也存在 `ro on:bool`。修它等于重签 nova 冻结面（175 类型），
  属 nova 发布口径，挂账待明示。

### 📋 Notes
- **T63 验收**：check_all **47/47**、pytest **40 passed**（新增 `tests/test_segmented_control.py` 6 项）、verify_gallery **13/13**、verify_demos **12/12**、`audit_showcase --all` 装配态三态出图 PASS。
- 版本口径：`pyproject` 的 `version` / `dependencies` 字面仍按伙伴 11:1x「先别动 pyproject」挂账，本库继续以 `pip install -e . --no-deps` 接入本机验证；`__about__` 已升 0.3.0，重装 editable 后 importlib 元数据与 `__about__` 方一致。
- 本轮为本地实现；commit / tag / PyPI 上传须 CSA 明示。

## [Unreleased] — 12-09 16:4x · T69 下游校准：nova 1.19.0 退场后三处断链修净

> pyside-nova 1.19.0（T69）删除了 13 个 `@orbit-forward` 转发壳、`NovaDataGrid` 的 nova 侧转发壳，
> 以及 `pyside_nova.datagrid` 转发 shim。本库是这批类型的**唯一物理实现方**，须同步自己的引用。

### 🐛 Fixed
- **三个 demo 的导入悬空**：`examples/controls/datagrid_demo/data.py`、`examples/layout_shell/ai_report/data.py`、
  `examples/layout_shell/ai_report/pipeline.py` 仍 `from pyside_nova.datagrid import …` —— 该包已随 T69 删除，
  改为 `from pyside_orbit.datagrid import …`（只换模块前缀，导入名单与语义不变）。
- **测试判据过期**：`tests/test_datagrid_data_layer.py::test_nova_shim_points_here` 原断言「nova 侧 shim 存在且
  指向本库」；改判 `test_nova_shim_retired_in_1190` —— shim 目录**不存在**、本库 `datagrid/model.py` 存在。

### 📝 Docs
- `src/pyside_orbit/datagrid/__init__.py` 文档串：注明 shim 于 nova 1.19.0 / T69 退场，直接用 `pyside_orbit.datagrid`。
- `docs/MIGRATION_FROM_NOVA.md`：提升控件表的「迁出后」列由「17 行转发壳 / 转发 shim」改为「已删（1.19.0 / T69）」；
  「同一文件会有歧义」的旧提示改为「不再歧义，但仍建议限定名」；Python 示例删掉 shim 备选、`init_orbit` 注释同步。

### ✅ 复核
- `check_all` **55/55 ALL GREEN**（demo 三条契约仍 PASS）、pytest **166 passed**、两个 demo 模块单独导入冒烟 PASS。
- **零** commit / push / tag / PyPI。**未发版**：本次是工作树校准；0.3.x 发版口径（本库 gate 仍判
  `pkg == apiVersion`，等价于只许 `X.Y.0`）仍待伙伴定 —— 若要发 patch，须先把判据放宽为 major.minor 相等
  （nova 侧本轮已按 T69 放宽，本库留作挂账）。

## [0.4.0] - 2026-12-09（工作树，未发版）
### ✨ Features
- **新增 `pyside_orbit.store`（Pinia 契约落地，P0–P4 一次实施）**：`NovaStore` / `@store` /
  `@computed`（依赖递归摊平）/ `@action` / `patch` / `patch_with` / `reset` / `replace_state` /
  `subscribe` / `on_action` / `dispose` / `diagnostics`，共 12 个源文件、8 个导出面。
  - **P0 合同测试**：`tests/test_qtqmlfeatures_contract.py` **8 条**，把 `QtQmlFeatures` 的六类行为
    （属性注册 / computed 只读 / computed 的 changed 不触发 / 链式 computed 不失效 / 双层装饰丢字段 /
    `blockSignals` 冻结 QML 绑定）钉在 6.12.0 版本上。Qt 升级此文件先红，再谈业务回归。
  - **P1 核心**：写入守卫（线程 / 非 action / 未知字段 / dispose 后写）、类级字段缓存（1.7x 而非 4.0x）、
    诊断 8 项 + 环形缓冲 50、`StoreHarness` 无 GUI 测试台。`tests/test_store_core.py` **30 条**全绿。
  - **P2 治理**：`AuditPlugin`（一条 action 一条台账，`__audit_fields__` 白名单 + 敏感字段强制 `***`）、
    `BudgetPlugin`（action 粒度通知预算，200 / 2000 双阈值）、`scan.py` 静态守卫三条
    （Pinia 原名 / 订阅 computed / 业务直导 `QtQmlFeatures`）。`tests/test_store_governance.py` **13 条**。
  - **P3 持久化**：`PersistPlugin` + `JsonFileBackend` / `MemoryBackend`（原子写 + `os.replace`），
    schema 迁移链、损坏不覆盖、未来版本拒绝、`after_hydrate` 回调、`reset(to_persisted)`。
    `tests/test_store_persist.py` **12 条**。
  - **P4 文档与示例**：`docs/STORE.md`（法源）、`docs/STORE_MIGRATION.md`（Pinia 对照 + 为何不做自动改写）、
    `examples/store/cart/`（store + QML + 离屏自检 **6/6 PASS**）。
- **【实测修正】`patch` 收尾改为两段式补发**：只补发叶子 `xxxChanged` **不够** ——
  `blockSignals` 期间写叶子后，绑定到 computed 的 QML 仍定格（实测：`items` 变了、`total` 不动）；
  必须再补发每个 computed 的 `xxxChanged` 才恢复。V2.0 方案 §3.2 只写了第一段，本轮按实测补齐，
  并由合同测试与 `test_qml_computed_binding_updates_after_patch` 双重锁死。
- **PySide6 地板 6.8 → 6.12.0**（`pyproject.toml`）：`QtQmlFeatures` 是 6.12 新增模块，
  不自研 400–600 行降级实现（双语义长期一致性成本高于收益）。`datagrid/model.py` 与
  `examples/controls/datagrid_demo/README.md` 的表述同步。

### 🔧 Changed
- `ENTERPRISE_LAYERS` 六包 → **七包**（加 `store`）；`tests/test_enterprise_layering.py` 增 `store: []`，
  用 AST 守住「store 不得 import db/workers」——分层从文档口号变成可执行断言。
- `scripts/check_all.py` **55 → 58 项**：旗舰栈包数改 7，新增「store 合同测试 / store 法源文档 / store demo 齐备」。
- `docs/ENTERPRISE_STACK.md`：头部法源范围、§1 分层图与物理布局树补 `store/`，说明其为叶子包的理由。

### ✅ 复核
- `check_all` **58/58 ALL GREEN**；pytest **229 passed**（原 166 + 新增 63）；
  `examples/store/cart/verify_offscreen.py` **6/6 PASS**（含「patch 后 computed 绑定必刷新」）；
  `ruff check` 新增代码全净（存量 10 项不动）。
- **零** commit / push / tag / PyPI；`__about__` 仍 0.3.0，版本号与冻结面重签随发版一并处理。

### 🔓 版本门禁放宽（T71 · 12-09 18:5x · 伙伴「先 push 到 pyside_orbit，gate 放宽到 major.minor」）
- **判据**：`scripts/check_all.py` 的「版本对齐」由 `pkg == apiVersion` 放宽为 **major.minor 相等**
  （`api_minor(pkg) == api_minor(api)`），与 pyside-nova T69 同口径 —— `0.3.x` / `0.4.x`
  的 patch 发布不再被门禁挡在 `X.Y.0` 之外。项名改为「版本对齐（major.minor）」。
- **唯一派生点**：`scripts/gen_api_freeze.py` 新增 `api_version_of(version)`（`X.Y.Z` → `X.Y.0`）
  与 `api_minor(version)`（`X.Y.Z` → `X.Y`），`_about()` 改走 `api_version_of()`；
  与 `pyside-nova/scripts/gen_api_freeze.py::api_version_of` 同实现，不在别处另写版本拆解。
- **不放宽成空校验**：上方「冻结面一致」仍把磁盘 `api/orbit-api-<apiVersion>.json` 与
  现场 `build_manifest()` 逐字比对；新增 `tests/test_api_freeze_version_gate.py` **5 条**
  （patch 不重签 / 跨 minor 必红 / 产物 `apiVersion` 派生自 `packageVersion` /
  反向锁「`pkg == api` 不得回潮」「判据不得删成空校验」）。
- **发版指引**：升 `__about__` 到 `0.3.1` 一类 patch 后须重跑 `gen_api_freeze.py` ——
  只更新产物里的 `packageVersion` 元数据，**apiVersion / 清单名 / 指纹 / 类型面不变**，
  否则「冻结面一致」会因 `packageVersion` 漂移而红；additive 升 `0.4.0` 才按 minor 重签。
- **复核**：`gen_api_freeze.py --check` **PASS**（指纹 `644cf64d96dfb13b` / 15 类型零漂移）·
  `check_all` **58/58 ALL GREEN** · pytest **229 → 234 passed** · `ruff` 新增全净。
- **状态**：`__about__` 仍 `0.3.0`；**零**升版 / tag / PyPI。本改动随本次提交入库。

## [Unreleased] — 12-09 19:4x · 开发环境升级 PySide6 6.12.1（地板不变）

### 🔧 Changed
- **本机 `pyside6_nova` 环境**升至 **PySide6 6.12.1 / Qt 6.12.1**（元包 / Addons / Essentials /
  shiboken6 `6.12.1`，Pdf / WebEngine `6.12.1.140`）；**地板 `PySide6>=6.12.0` 不动**
  （最低兼容线，6.12.1 天然满足；`QtQmlFeatures` 自 6.12.0 起提供）。
- 新增 `docs/QT_COMPATIBILITY.md`（验证矩阵唯一事实源）；README 中英各加一行口径注。
- 修净 `src/pyside_orbit/store/persist.py` 两处 `SIM105`（`try/except/pass` → `contextlib.suppress`），
  兑现「新增必净」；`tests/test_store_persist.py` **12 passed**。
- **史料性 `6.12.0` 不回改**：T70 CHANGELOG 段、`tests/test_qtqmlfeatures_contract.py` 的
  「断言 6.12.0 现状」设计说明（6.12.1 复验 8/8 通过）、`resources_rc.py` 的 RCC 注释。

### ✅ 6.12.1 实测复核（P0 合同测试是重点）
- **P0 `test_qtqmlfeatures_contract.py` 8/8 PASS** —— 六条 QtQmlFeatures 硬事实**未漂移**。
- `pytest tests -q` **234 passed** · `check_all` **58/58 ALL GREEN** ·
  `gen_api_freeze --check` **PASS**（`644cf64d96dfb13b` / 15 类型零漂移）·
  `examples/store/cart` 离屏 **6/6** · `NovaStore-可行性原型.py` **9/9**（性能判据不变）·
  `ruff` 新增全净。
- 冻结面 / QML / `__about__` 零改动（仍 `0.3.0`）。

### ⚠️ 坑位 96
见 `docs/QT_COMPATIBILITY.md §4`：pip 升级若遇 `~` 残留会删掉 `PySide6/__init__.py` 导致
`DLL load failed`，须 `--force-reinstall --no-deps PySide6_Essentials==6.12.1` 恢复。
