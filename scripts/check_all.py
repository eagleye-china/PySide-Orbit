#!/usr/bin/env python3
# scripts/check_all.py
"""pyside-orbit 总门禁：结构 + a11y + 冻结面 + 依赖边界 + 包版本 + demo/画廊契约。"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
QML_ROOT = ROOT / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit"
# 15 = 13 提升组合壳（T56 自 nova LayoutShell 迁入）+ 2 提升控件
# （NovaDataGrid T58 迁入 · NovaSegmented「三象」0.3.0 新增）
EXPECT = {"NovaSetupWizard", "NovaDesktop", "NovaMobile", "NovaFlexLayout",
          "NovaChat", "NovaAgent", "NovaDE", "NovaCopilot", "NovaAIReport",
          "NovaOrbit", "NovaIncubator", "NovaKiosk", "NovaSmart",
          "NovaDataGrid", "NovaSegmented"}
# 提升控件集（物理位于 Controls/），其余为组合壳（物理位于 LayoutShell/）
CONTROLS = {"NovaDataGrid", "NovaSegmented"}
SHELLS = EXPECT - CONTROLS

errors: list[str] = []
checks: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    checks.append((name, ok, detail))
    if not ok:
        errors.append(f"{name}: {detail}")


def qml_map() -> dict[str, Path]:
    """从 qmldir 解析 {类型名: 真实路径}。

    T60（12-09）：物理文件按 LayoutShell/ 与 Controls/ 分组归档，qmldir 是唯一事实源；
    禁止再按 ``QML_ROOT / f"{name}.qml"`` 猜路径 —— 猜法在拆目录后必然失效。
    """
    out: dict[str, Path] = {}
    for ln in (QML_ROOT / "qmldir").read_text(encoding="utf-8").splitlines():
        parts = ln.strip().split()
        if len(parts) >= 3 and parts[1].startswith("1."):
            out[parts[0]] = QML_ROOT / parts[2]
    return out


def main() -> int:
    # 1) 结构：qmldir 导出 = 物理 .qml = EXPECT（物理文件在 LayoutShell/ 与 Controls/ 子目录）
    qmldir = (QML_ROOT / "qmldir").read_text(encoding="utf-8")
    exported = {ln.split()[0] for ln in qmldir.splitlines()
                if ln.strip() and len(ln.split()) >= 3 and ln.split()[1].startswith("1.")}
    physical = {p.stem for p in QML_ROOT.rglob("*.qml")}
    files = qml_map()
    n = len(EXPECT)
    check(f"qmldir 导出={n}", exported == EXPECT, f"导出={len(exported)} 缺={EXPECT-exported} 多={exported-EXPECT}")
    check(f"物理 .qml={n}", physical == EXPECT, f"物理={len(physical)} 缺={EXPECT-physical} 多={physical-EXPECT}")
    check("qmldir 路径全存在", all(f.is_file() for f in files.values()),
          f"缺文件={[k for k, v in files.items() if not v.is_file()]}")
    check("导出=物理", exported == physical, f"差集={exported ^ physical}")

    # 1b) 物理分组（T60）：LayoutShell/ 组合壳 + Controls/ 提升控件
    ls = {p.stem for p in (QML_ROOT / "LayoutShell").glob("*.qml")}
    ct = {p.stem for p in (QML_ROOT / "Controls").glob("*.qml")}
    check(f"物理分组 LayoutShell={len(SHELLS)}", ls == SHELLS, f"实得 {len(ls)}：{sorted(ls)}")
    check(f"物理分组 Controls={len(CONTROLS)}", ct == CONTROLS, f"实得 {sorted(ct)}")

    # 2) 依赖边界：只允许 QtQuick 族 + 底层 nova 的 Controls/Services/Design，不得引其它库模块。
    #    NovaDataGrid 是数据视图控件，额外需要 QtQuick.Controls/Layouts 与 QtQml.Models（T58）。
    allowed = {"QtQuick", "Nova.Controls", "Nova.Services", "Nova.Design", "Nova.Behaviors"}
    allowed_extra = {"NovaDataGrid": {"QtQuick.Controls", "QtQuick.Layouts", "QtQml.Models"}}
    for comp in sorted(EXPECT):
        text = files[comp].read_text(encoding="utf-8")
        imports = {ln.split()[1] for ln in text.splitlines() if ln.strip().startswith("import ")}
        bad = imports - allowed - allowed_extra.get(comp, set())
        check(f"{comp} import 边界", not bad, f"越界={bad}")

    # 3) 内部耦合：3 处引用必须在 orbit 内（不指回 nova LayoutShell）
    couple = {"NovaDE": ["NovaAgent"], "NovaCopilot": ["NovaAgent", "NovaDE"],
              "NovaOrbit": ["NovaChat"]}
    for comp, deps in couple.items():
        text = files[comp].read_text(encoding="utf-8")
        missing = [d for d in deps if d not in text]
        check(f"{comp} 内部耦合在库内", not missing, f"缺依赖={missing}")

    # 4) a11y 契约
    from check_a11y import scan as a11y_scan
    _, a11y_errors = a11y_scan()
    check(f"a11y {n}/{n}", not a11y_errors, "; ".join(a11y_errors[:3]))

    # 5) 冻结面
    from gen_api_freeze import _about, api_minor, build_manifest
    man = build_manifest()
    ap = ROOT / "api" / f"orbit-api-{man['apiVersion']}.json"
    check("冻结面产物存在", ap.is_file(), str(ap))
    if ap.is_file():
        check("冻结面一致", json.loads(ap.read_text(encoding="utf-8")) == man, "指纹漂移")
    check(f"冻结 {n} 类型", man["counts"]["total"] == n, str(man["counts"]))

    # 5b) 冻结面成员必须是**组件根层**成员（T67）。
    # 起因：`members()` 原本是纯行级正则，`delegate: Item { readonly property bool on }`
    # 这类委托作用域声明被当成组件公开面 —— NovaSegmented 多出 `ro on:bool`，
    # NovaDataGrid 多出 19 项委托属性（同一名字重复 4 次）与 8 个回调名。
    # 这里守两条可从产物直接观察的不变式：成员不重复、props 不空
    # （后者是 T58「正则失配 → 全库 props 记 0」的直接后果）。
    dups = {t: k for t, v in man["types"].items()
            for k in ("props", "signals", "methods")
            if len(v[k]) != len(set(v[k]))}
    check("冻结面成员无重复", not dups, f"重复={dups}")
    empty = [t for t, v in man["types"].items() if not v["props"]]
    check("冻结面 props 非空", not empty, f"空 props 类型={empty}")
    pkg, api = _about()
    # T71：冻结面「按 minor 签、按 patch 发」（与 pyside-nova T69 同口径）。
    # 判据由「包版本 == apiVersion」放宽为「major.minor 相等」：0.3.1 一类 patch
    # 发布不重签清单，清单名 / apiVersion 仍为 0.3.0，packageVersion 记真实版本。
    # 放宽的是判据而非校验本身 —— 上面「冻结面一致」仍把磁盘 json 与现场 build
    # 逐字比对，产物里混入其它 minor 的 apiVersion 一样会红。
    check("版本对齐（major.minor）", api_minor(pkg) == api_minor(api), f"pkg={pkg} api={api}")

    # 6) pyproject 依赖 nova
    pp = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    check("依赖 pyside-nova", "pyside-nova>=" in pp, "缺少底层依赖声明")

    # 6b) 打包必须递归捞到两层下的组件 QML。
    # 起因：`qml/Nova/Orbit/*` 不递归，只捞到同级 qmldir —— 打出的 wheel 里
    # 15 个组件 QML 全缺（组件库发出去成空壳），而源码树、demo、画廊全正常，
    # 只有解包 wheel 才看得见。这里做配置级判据，成本 0，防复发。
    data_block = pp.split("[tool.setuptools.package-data]", 1)[-1].split("\n[", 1)[0]
    nested_ok = ("qml/Nova/Orbit/*/*.qml" in data_block) or ("qml/Nova/Orbit/**" in data_block)
    check("打包含嵌套 QML", nested_ok,
          "package-data 未覆盖 qml/Nova/Orbit/<子目录>/*.qml" if not nested_ok else "")

    # 7) T56 迁入的 11 个独立 demo：目录齐、init 换成 orbit、QML 走 Nova.Orbit
    demos = ROOT / "examples" / "layout_shell"
    for d in ("setup_wizard", "desktop", "mobile", "flex_layout", "chat",
              "agent", "de", "copilot", "ai_report", "orbit", "incubator"):
        rd, qml = demos / d / "run.py", demos / d / "main.qml"
        ok = rd.is_file() and qml.is_file()
        if ok:
            runner = rd.read_text(encoding="utf-8")
            view = qml.read_text(encoding="utf-8")
            ok = ("init_orbit(engine)" in runner and "init_nova" not in runner
                  and "import Nova.Orbit" in view
                  and "Nova.Composite.LayoutShell" not in view)
        check(f"demo {d}", ok, "缺文件或仍接 nova")

    # 7b) T58 提升控件 demo：NovaDataGrid（nova examples/controls → orbit examples/controls）
    gdir = ROOT / "examples" / "controls" / "datagrid_demo"
    grd, gqml = gdir / "run.py", gdir / "main.qml"
    ok = grd.is_file() and gqml.is_file()
    if ok:
        runner = grd.read_text(encoding="utf-8")
        view = gqml.read_text(encoding="utf-8")
        ok = ("init_orbit(engine)" in runner and "init_nova" not in runner
              and "from pyside_orbit.datagrid import" in runner and "pyside_nova" not in runner
              and "import Nova.Orbit as Orbit" in view and "Orbit.NovaDataGrid {" in view)
    check("demo datagrid", ok, "缺文件或仍接 nova")

    # 8) T57 画廊：组合壳独立预览页，页名集合 = 组合壳集合（提升控件 NovaDataGrid /
    #    NovaSegmented 的预览由 examples/controls/ 下的独立 demo 承载，不进组合壳画廊）
    gal_qml = ROOT / "examples" / "gallery" / "layout_shells.qml"
    gal_py = ROOT / "examples" / "gallery" / "layout_shells.py"
    check("画廊文件齐备", gal_qml.is_file() and gal_py.is_file(), "缺 layout_shells.qml/.py")
    if gal_qml.is_file():
        g = gal_qml.read_text(encoding="utf-8")
        m = re.search(r"shellNames:\s*\[(.*?)\]", g, re.S)
        names = set(re.findall(r'"([^"]+)"', m.group(1))) if m else set()
        pages = len(re.findall(r"^    Component \{ id: pg", g, re.M))
        shells = SHELLS
        check(f"画廊 {len(shells)} 页名=组合壳集", names == shells, f"页名={len(names)} 差集={names ^ shells}")
        check(f"画廊页组件={len(shells)}", pages == len(shells), f"Component 页={pages}")
        check("画廊 import Nova.Orbit", "import Nova.Orbit" in g and "Nova.Composite.LayoutShell" not in g, "仍指 nova LayoutShell")
        check("画廊入口接 init_orbit", "init_orbit(engine)" in gal_py.read_text(encoding="utf-8")
              and "init_nova" not in gal_py.read_text(encoding="utf-8"), "仍接 init_nova")

    # 9) 0.3.0 企业级旗舰栈：六个业务包齐备 / 公开面齐 / 驱动隔离 / 文档与 demo 在位。
    #    0.4.0 增 `store`（视图态叶子包）。这是"组件库为什么不平铺"的制度化：
    #    包按职责切，依赖方向由 tests/test_enterprise_layering.py 用 AST 守，
    #    这里只做结构存在性判定。
    mod = ROOT / "src" / "pyside_orbit"
    layers = ("db", "repositories", "models", "workers", "bridge", "runtime", "store")
    missing = [layer for layer in layers if not (mod / layer / "__init__.py").is_file()]
    check(f"旗舰栈 {len(layers)} 包齐备", not missing, f"缺={missing}")

    no_all = [layer for layer in layers
              if "__all__" not in (mod / layer / "__init__.py").read_text(encoding="utf-8")]
    check("旗舰栈公开面 __all__", not no_all, f"缺={no_all}")

    # 9b) store：合同测试（设计地基）+ 法源文档 + 可运行示例，三者缺一不可。
    check("store 合同测试", (ROOT / "tests" / "test_qtqmlfeatures_contract.py").is_file(),
          "缺 tests/test_qtqmlfeatures_contract.py")
    check("store 法源文档", (ROOT / "docs" / "STORE.md").is_file(), "缺 docs/STORE.md")
    cart = ROOT / "examples" / "store" / "cart"
    check("store demo 齐备",
          all((cart / name).is_file() for name in ("run.py", "main.qml", "store.py", "verify_offscreen.py")),
          "缺 examples/store/cart/ 四件")

    leak = [p.relative_to(mod).as_posix() for p in mod.rglob("*.py")
            if "import sqlite3" in p.read_text(encoding="utf-8")
            and not p.relative_to(mod).as_posix().startswith("db/")]
    check("sqlite3 只在 db/", not leak, f"越界={leak}")

    check("旗舰栈方案文档", (ROOT / "docs" / "ENTERPRISE_STACK.md").is_file(),
          "缺 docs/ENTERPRISE_STACK.md")

    board = ROOT / "examples" / "enterprise" / "taskboard"
    ok = all((board / name).is_file() for name in ("run.py", "main.qml", "verify_offscreen.py"))
    if ok:
        runner = (board / "run.py").read_text(encoding="utf-8")
        view = (board / "main.qml").read_text(encoding="utf-8")
        ok = ("init_orbit(engine)" in runner
              and "from pyside_orbit.bridge import" in runner
              and "from pyside_orbit.db import" in runner
              and "import Nova.Orbit as Orbit" in view
              and "Orbit.NovaSegmented" in view)
    check("demo taskboard", ok, "缺文件或未接 orbit 旗舰栈")

    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'} {name:32s} {detail}")
    print(f"\n总计 {len(checks)} 项：{sum(1 for _,ok,_ in checks if ok)} PASS / {len(errors)} FAIL")
    if errors:
        print("\n失败项：")
        for e in errors:
            print("  -", e)
        return 1
    print("ALL GREEN")
    return 0


if __name__ == "__main__":
    sys.exit(main())
