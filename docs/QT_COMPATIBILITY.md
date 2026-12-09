# PySide6 版本验证矩阵

> 状态：12-09 现行 · **最低兼容地板 `PySide6>=6.12.0` 不变** · 开发 / CI 验证版本 **PySide6 6.12.1**
> 本文件是「哪个版本被验证过」的唯一事实源；改地板须同步 `pyproject.toml`、README 中英、
> CONTRIBUTING 与 `pyproject` 断言（ nova 侧 `test_nova_markdown` / `test_nova_table` ）。

## 1. 两个版本号不要混

| 概念 | 值 | 含义 |
| :--- | :--- | :--- |
| 最低兼容地板 | `PySide6>=6.12.0` | 对外承诺的下限。`QtQmlFeatures`（PYSIDE-3302）自 6.12.0 起提供，6.12.1 天然满足 |
| 开发 / CI 验证版本 | `PySide6 6.12.1` / `Qt 6.12.1` | 本机 `pyside6_nova` 环境与全部门禁实际运行的版本 |

**为什么不把地板抬到 `>=6.12.1`**：6.12.1 是 Qt 6.12 LTS 的首个 patch（2026-12-01），
带来 500+ 缺陷修复、安全改进与质量增强，但**不引入新特性**；所有 API 在 6.12.0 已具备。
抬地板等于无理由排除仍用 6.12.0 的用户，且与「抬到 6.12 只为拿到 `QtQmlFeatures`」的立论不符。
安全与质量收益通过「开发环境升级 + 文档建议」传达，不通过收紧对外兼容线传达。

## 2. 6.12.1 升级实测（2026-12-09 · Windows 11 / Python 3.14.7）

| 判据 | 结果 |
| :--- | :--- |
| 环境 | PySide6 / Addons / Essentials / shiboken6 `6.12.1`；Pdf / WebEngine `6.12.1.140`；Qt `6.12.1`；`pip check` 无破损；9 个 Qt 模块全部可导入 |
| **P0 QtQmlFeatures 合同测试** | **8/8 PASS** |
| 六条 Qt 行为硬事实 | **未漂移**：① 模块位于 `PySide6.QtQmlFeatures`；② 链式 computed 不失效（依赖须摊平到叶子）；③ computed 有 `xxxChanged` 但赋值叶子不触发；④ `blockSignals` 期间写入令 QML 绑定定格；⑤ `@auto_properties` 单层注册；⑥ 跨线程写静默成功 |
| `pytest tests -q` | **234 passed**（P0 合同 8 / 核心 30 / 治理 13 / 持久化 12 / 其余存量） |
| `check_all` | **58/58 ALL GREEN** |
| `gen_api_freeze --check` | **PASS**：`orbit-api-0.3.0.json` 指纹 `644cf64d96dfb13b` / 15 类型零漂移 |
| `examples/store/cart` 离屏 | **6/6 PASS**（含「patch 后 computed 绑定必刷新」） |
| `NovaStore-可行性原型.py` | **9/9 PASS**（6.12.1 下行为与性能判据不变：1000 次 patch 37.6 ms / 直写 32.7 ms / 1.15x） |
| `ruff` | 新增代码全净（存量 10 项不动；另修净 `store/persist.py` 两处 SIM105） |

## 3. 史料性 `6.12.0` 记录（逐字不回改）

- `SPEC_V2_COMPAT.md` / `CHANGELOG.md` 的「Qt 6.12.0 技术可行性实测」「Verified（Qt 6.12.0 关键坑位沉淀）」；
- 两仓 `CHANGELOG.md` 的 T70 段（地板由 `>=6.8` 抬至 `>=6.12.0` 的当时记录）；
- `src/pyside_nova/resources/resources_rc.py` / `src/pyside_orbit/resources/resources_rc.py` 的 RCC 生成注释
  `Created by: The Resource Compiler for Qt version 6.12.0`；
- 交接快照深处的「环境约定：… PySide6 6.12.0」行 —— 已由顶部现行段「本机环境 12-09 升级至 6.12.1」覆盖，原文留档；
- `tests/test_qtqmlfeatures_contract.py` 的「断言的是 6.12.0 的现状」设计说明（6.12.1 复验 8/8 通过，行为未变）。

## 4. 升级操作与坑位 96

```bash
python -m pip install -U "PySide6==6.12.1"
# 升级后必跑：P0 合同测试 + 两仓全量门禁（本页 §2）
```

**坑位 96**：若环境里残留 `~yside6_essentials-*.dist-info`（上次不完整安装留下的 `~` 前缀目录），
`pip` 判定 `PySide6_Essentials` 已满足而不重装，但卸载元包 `6.12.0` 时会删掉共享目录里的
`PySide6/__init__.py` → `import PySide6.QtCore` 报 `DLL load failed: 找不到指定的模块`。
修法：`python -m pip install --force-reinstall --no-deps "PySide6_Essentials==6.12.1"`，
并把 `~` 残留目录**改名归档**（不删除）。升级完成后用 `pip check` + 模块导入全检确认环境完整。
