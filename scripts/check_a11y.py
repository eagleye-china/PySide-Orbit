#!/usr/bin/env python3
# scripts/check_a11y.py
"""pyside-orbit a11y 契约门禁：13 项提升组合壳 decorative + 2 项提升控件 interactive。

对齐 pyside-nova 的 check_a11y.py 口径：qmldir 导出类型必须在契约表登记；
- decorative：不得挂 Accessible.role/name，且须带 `a11y: decorative` 标记注释；
- interactive：必须有 Accessible.role + Accessible.name + 键盘入口（activeFocusOnTab
  或继承自 Nova 组件）+ 至少一条 Keys.on* + NovaFocusRing。

T58（2026-12-09）：NovaDataGrid 自 nova Nova.Controls 迁入，是首个 interactive 类型。
nova 侧的薄转发壳与 `pyside_nova.datagrid` shim 已于 nova 1.19.0（T69）整体退场，
本库是这 14 个类型的唯一实现与语义事实源。
0.3.0（2026-12-09）：NovaSegmented「三象」分段选择器入列，第 2 个 interactive 类型。
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML_ROOT = ROOT / "src" / "pyside_orbit" / "qml" / "Nova"
MODULE = "Orbit"
DECORATIVE = "decorative"
INTERACTIVE = "interactive"
MARKER = "a11y: decorative"
ROOT_TYPE_RE = re.compile(r"^([A-Z][A-Za-z0-9_.]*)\s*\{", re.MULTILINE)


def root_type(text: str) -> str:
    for m in ROOT_TYPE_RE.finditer(text):
        if m.group(1) != "Component":
            return m.group(1)
    return ""

# 13 项提升组合壳契约表：{类型: (分类, 角色, 名称来源)}
ORBIT: dict[str, tuple[str, str, str]] = {
    "NovaSetupWizard": (DECORATIVE, "-", "安装/配置向导骨架，语义由注入槽位承担"),
    "NovaDesktop": (DECORATIVE, "-", "桌面应用顶层根壳"),
    "NovaMobile": (DECORATIVE, "-", "移动应用顶层根壳"),
    "NovaFlexLayout": (DECORATIVE, "-", "企业大屏弹性布局根壳"),
    "NovaChat": (DECORATIVE, "-", "AI 对话主窗口骨架，气泡语义由注入 NovaChatMessage 承担"),
    "NovaAgent": (DECORATIVE, "-", "智能体任务执行工作台骨架，语义由注入槽位承担"),
    "NovaDE": (DECORATIVE, "-", "数字员工岗位工作台骨架，语义由注入槽位承担"),
    "NovaCopilot": (DECORATIVE, "-", "增强型协作面板骨架，语义由注入槽位承担"),
    "NovaAIReport": (DECORATIVE, "-", "智能报表工作台骨架，语义由注入槽位承担"),
    "NovaOrbit": (DECORATIVE, "-", "意图轨道工作台骨架，语义由注入槽位承担"),
    "NovaIncubator": (DECORATIVE, "-", "应用孵化器工作台骨架，语义由注入槽位承担"),
    "NovaKiosk": (DECORATIVE, "-", "通用 Kiosk 一体机壳骨架，语义由注入槽位承担"),
    "NovaSmart": (DECORATIVE, "-", "智慧工厂认知底座舞台壳骨架，语义由注入槽位承担"),
    # T58 提升控件：NovaDataGrid 企业级数据网格（TableView 真虚拟化 + Python 数据管道）
    "NovaDataGrid": (INTERACTIVE, "Table", "a11yLabel → title"),
    # 0.3.0 提升控件：NovaSegmented「三象」分段选择器 —— 单一 radio 语义（子按钮 Accessible.ignored）
    "NovaSegmented": (INTERACTIVE, "RadioButton", "a11yLabel → 当前段 label"),
}
TABLE = {MODULE: ORBIT}


def parse_qmldir(path: Path) -> list[tuple[str, str]]:
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        parts = ln.split()
        if len(parts) >= 3 and parts[1].startswith("1.") and not ln.startswith("#"):
            out.append((parts[0], parts[2]))
    return out


def scan() -> tuple[list[dict], list[str]]:
    rows: list[dict] = []
    errors: list[str] = []
    for module, table in TABLE.items():
        qmldir = QML_ROOT / module / "qmldir"
        if not qmldir.exists():
            errors.append(f"缺少 qmldir：{qmldir}")
            continue
        for type_name, file_name in parse_qmldir(qmldir):
            expect = table.get(type_name)
            if expect is None:
                errors.append(f"[{module}] {type_name} 未在契约表登记")
                continue
            kind, role, name_src = expect
            qml = qmldir.parent / file_name
            text = qml.read_text(encoding="utf-8") if qml.exists() else ""
            if not qml.exists():
                errors.append(f"[{module}] {type_name} 物理文件缺失：{file_name}")
                continue
            has_role = "Accessible.role" in text
            has_name = "Accessible.name" in text
            marked = MARKER in text
            # 继承式契约：根类型是 Nova 组件时键盘路径由基类提供（本模块暂无此形态，口径预留）
            base = root_type(text)
            inherits_nova = base.startswith("Nova") and base != type_name
            has_tab = "activeFocusOnTab" in text or inherits_nova
            has_keys = "Keys.on" in text or inherits_nova
            has_ring = "NovaFocusRing" in text
            ok = True
            if kind == DECORATIVE:
                if has_role or has_name:
                    errors.append(f"[{module}] {type_name}（decorative）不应挂 Accessible.*")
                    ok = False
                if not marked:
                    errors.append(f"[{module}] {type_name}（decorative）缺 `{MARKER}` 标记注释")
                    ok = False
            elif kind == INTERACTIVE:
                if not has_role:
                    errors.append(f"[{module}] {type_name}（interactive）缺 Accessible.role")
                    ok = False
                if not has_name:
                    errors.append(f"[{module}] {type_name}（interactive）缺 Accessible.name")
                    ok = False
                if not has_tab:
                    errors.append(f"[{module}] {type_name}（interactive）缺键盘入口 activeFocusOnTab")
                    ok = False
                if not has_keys:
                    errors.append(f"[{module}] {type_name}（interactive）缺按键路径 Keys.on*")
                    ok = False
                if not has_ring:
                    errors.append(f"[{module}] {type_name}（interactive）缺 NovaFocusRing")
                    ok = False
            rows.append({"module": module, "type": type_name, "a11y": kind, "ok": ok})
    return rows, errors


def main() -> int:
    rows, errors = scan()
    for r in rows:
        print(f"  [{r['module']}] {r['type']:20s} {r['a11y']:11s} {'OK' if r['ok'] else 'FAIL'}")
    if errors:
        print(f"\nA11Y FAIL {len(errors)}:")
        for e in errors:
            print("  -", e)
        return 1
    kinds = {r["a11y"] for r in rows}
    print(f"\nA11Y PASS: {len(rows)}/{len(rows)} 契约齐备"
          f"（{' · '.join(sorted(kinds))}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
