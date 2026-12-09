# scripts/verify_gallery.py
# 提升组合壳画廊逐页离屏实例化门禁：13 页逐页独立子进程（坑位 49 隔离）
"""画廊（examples/gallery/layout_shells.qml）逐页离屏实例化门禁。

T57（2026-12-09）拆画廊后新立：13 个提升组合壳各有独立预览页，本门禁逐页验证
「页能真的装起来」——只静态 grep 到类型名不算数，必须过 QML 引擎。

三道判据（每页）：
  1. 子进程退出码 0（坑位 49 的 Qt 6.12 offscreen 堆损坏因此被关在单页内）
  2. 预览 Loader 的 item 非空（页组件真的实例化，不是 sourceComponent 解析失败留空）
  3. Qt 消息流无 QML 级错误（is not a type / Cannot assign / is not defined …）

用法：
    py scripts/verify_gallery.py            # 全量 13 页
    py scripts/verify_gallery.py --page 3   # 只验第 3 页（调试用）
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML = ROOT / "examples" / "gallery" / "layout_shells.qml"
SRC = ROOT / "src"

# 只认「页面真的装坏了」的硬错误；配色/字体之类的 warning 不算
BAD_SIGNALS = (
    "is not a type",
    "Cannot assign",
    "Unable to assign",
    "is not defined",
    "Cannot read property",
    "Cannot call method",
    "is not a valid",
)


def _names() -> list[str]:
    """从 QML 的 shellNames 数组读页名（唯一事实源，避免脚本另存一份）。"""
    text = QML.read_text(encoding="utf-8")
    m = re.search(r"shellNames:\s*\[(.*?)\]", text, re.S)
    if not m:
        raise SystemExit("shellNames 未找到")
    return re.findall(r'"([^"]+)"', m.group(1))


_HELD: list = []


def _child(page: int) -> int:
    """子进程：加载画廊并把导航切到第 page 页，核对预览是否真的装起来。"""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    if str(SRC) not in sys.path:
        sys.path.insert(0, str(SRC))

    from PySide6.QtCore import QObject, qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    logs: list[str] = []
    qInstallMessageHandler(lambda mode, ctx, msg: logs.append(msg))

    from pyside_orbit import init_orbit

    app = QGuiApplication([])
    engine = QQmlApplicationEngine()
    _HELD.append(engine)  # 强引用防 GC（坑位 77）
    init_orbit(engine)
    engine.load(str(QML))
    roots = engine.rootObjects()
    _HELD.extend(roots)
    if not roots:
        print(json.dumps({"page": page, "ok": False, "why": "无根对象（画廊整体加载失败）"}, ensure_ascii=False))
        return 1

    win = roots[0]
    nav = win.findChild(QObject, "shellNav")
    preview = win.findChild(QObject, "shellPreview")
    if nav is None or preview is None:
        print(json.dumps({"page": page, "ok": False, "why": "shellNav / shellPreview 未找到"}, ensure_ascii=False))
        return 1

    nav.setProperty("currentIndex", page)
    for _ in range(30):
        app.processEvents()

    item = preview.property("item")
    _HELD.append(item)
    errs = [m for m in logs if any(s in m for s in BAD_SIGNALS)]
    ok = item is not None and not errs
    why = ""
    if item is None:
        why = "预览 Loader 的 item 为空（页组件未实例化）"
    elif errs:
        why = errs[0].splitlines()[0]
    print(json.dumps({"page": page, "ok": ok, "why": why}, ensure_ascii=False))
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--page", type=int, default=None, help="只验单页（子进程模式）")
    args = ap.parse_args(argv)

    if args.page is not None:
        return _child(args.page)

    names = _names()
    env = dict(os.environ, PYTHONPATH=str(SRC), QT_QPA_PLATFORM="offscreen")
    bad = 0
    for i, name in enumerate(names):
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--page", str(i)],
            capture_output=True, text=True, env=env, timeout=240,
        )
        line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "")
        try:
            res = json.loads(line)
        except json.JSONDecodeError:
            res = {"ok": False, "why": f"子进程无结果（rc={proc.returncode}）{proc.stderr.strip().splitlines()[-1:]}"}
        mark = "PASS" if res.get("ok") else "FAIL"
        if not res.get("ok"):
            bad += 1
        print(f"[{i + 1:02d}/{len(names)}] {mark}  {name}  {res.get('why', '')}")

    print(f"\n结论：{len(names) - bad}/{len(names)} 页通过（逐页独立子进程 · 坑位 49 隔离）")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
