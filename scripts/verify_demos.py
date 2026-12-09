#!/usr/bin/env python3
# scripts/verify_demos.py
"""pyside-orbit 演示门禁：12 个独立 demo 逐个离屏实例化，验证能真跑起来。

为什么要逐个起子进程
--------------------
坑位 49：Qt 6.12 离屏（offscreen）下堆损坏是**概率性**的，同进程连跑多个
QGuiApplication 会把「上一个 demo 的崩溃」记到「下一个 demo」账上，账实不符。
故一个 demo 一个子进程，父进程只收 EXIT 码与结构化结论。

判据（三道，全过才算 PASS）
--------------------------
1. `run.py::main()` 返回 0（QML 无根对象会返回 1）；
2. 引擎确有根对象；
3. Qt 消息流里没有 QML 级错误（`is not a type` / `Cannot assign` / `Unable to assign`
   / `ReferenceError` / `TypeError` / `Non-existent attached object`）。

用法::

    python scripts/verify_demos.py            # 全部 12 个
    python scripts/verify_demos.py desktop    # 指定若干个
    python scripts/verify_demos.py --one X    # 内部用：单跑一个（父进程调用）
"""
from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_ROOT = ROOT / "examples" / "layout_shell"
# T58（2026-12-09）：NovaDataGrid 自 nova `examples/controls/` 迁入，demo 根与之不同
# （控件类 demo 归 controls/，组合壳 demo 归 layout_shell/），故按名映射真实目录。
DEMO_ROOTS = {
    "datagrid": ROOT / "examples" / "controls" / "datagrid_demo",
}

DEMOS = (
    "setup_wizard", "desktop", "mobile", "flex_layout",
    "chat", "agent", "de", "copilot", "ai_report",
    "orbit", "incubator", "datagrid",
)

# QML 级致命消息特征（大小写敏感，够用且不误伤主题/字体类提示）
FATAL_MARKS = (
    "is not a type",
    "Cannot assign",
    "Unable to assign",
    "ReferenceError",
    "TypeError:",
    "Non-existent attached object",
    "Cannot read property",
    "is not defined",
)


def run_one(demo: str) -> int:
    """子进程入口：真跑一个 demo，最后一行打印 JSON 结论。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    demo_dir = DEMO_ROOTS.get(demo, DEMO_ROOT / demo)
    if not demo_dir.is_dir():
        print(json.dumps({"demo": demo, "ok": False, "reason": "目录不存在"}))
        return 2

    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine

    fatal: list[str] = []

    def handler(mode, ctx, msg):  # noqa: ANN001 - Qt 签名
        if any(m in msg for m in FATAL_MARKS):
            fatal.append(msg.splitlines()[0][:200])

    qInstallMessageHandler(handler)

    engines: list[QQmlApplicationEngine] = []
    orig_init = QQmlApplicationEngine.__init__

    def patched_init(self, *a, **kw):  # noqa: ANN001
        orig_init(self, *a, **kw)
        engines.append(self)  # 强引用，避免离屏期间被 GC（坑位 49）

    QQmlApplicationEngine.__init__ = patched_init
    QGuiApplication.exec = lambda self: 0  # 加载完就退出，不进事件循环

    sys.path.insert(0, str(demo_dir))
    import importlib.util

    # ai_report 的宿主桥由 pipeline.inject() 返回，原 main() 把它绑在局部变量
    # `_handles` 上、靠 app.exec() 阻塞维持生命周期。本探针把 exec 打成立即返回，
    # main() 一 return 局部变量即被 GC → QML 绑定重算读到 null（坑位 77 同源）。
    # 故在此把 inject 的返回值收进探针的模块级列表，等价复刻「真跑时一直被引用」。
    keep_alive: list[object] = []
    if demo == "ai_report":
        import pipeline as _pipeline

        _orig_inject = _pipeline.inject

        def _keeping_inject(*a, **kw):  # noqa: ANN001
            handles = _orig_inject(*a, **kw)
            keep_alive.append(handles)
            return handles

        _pipeline.inject = _keeping_inject

    spec = importlib.util.spec_from_file_location(f"demo_{demo}", demo_dir / "run.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)

    rc = 1
    try:
        # 两个签名并存：ai_report 的 main(argv) 收参；其余 10 个 main() 无参。
        # 用签名判断而非 try/except TypeError —— 后者会吞掉 main 内部的真 TypeError。
        rc = module.main([]) if inspect.signature(module.main).parameters else module.main()
    except SystemExit as exc:  # demo 自己 sys.exit
        rc = int(exc.code or 0)

    roots = sum(len(e.rootObjects()) for e in engines)
    ok = rc == 0 and roots > 0 and not fatal
    reason = "" if ok else (
        f"rc={rc} roots={roots}" + (f" 致命消息={fatal[:2]}" if fatal else "")
    )
    print(json.dumps({"demo": demo, "ok": ok, "rc": rc, "roots": roots, "reason": reason}))
    return 0 if ok else 1


def main(argv: list[str]) -> int:
    if "--one" in argv:
        return run_one(argv[argv.index("--one") + 1])

    targets = [a for a in argv[1:] if not a.startswith("-")] or list(DEMOS)
    unknown = [d for d in targets if d not in DEMOS]
    if unknown:
        print(f"未知 demo：{unknown}", file=sys.stderr)
        return 2

    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_LOGGING_RULES="qt.qpa.*=false")
    passed, failed = 0, []
    print(f"{'demo':<14}{'结果':<6}备注")
    print("-" * 62)
    for demo in targets:
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--one", demo],
            capture_output=True, text=True, env=env, timeout=180,
        )
        payload = None
        for line in reversed(proc.stdout.strip().splitlines()):
            if line.startswith("{"):
                try:
                    payload = json.loads(line)
                    break
                except json.JSONDecodeError:
                    continue
        if payload is None:
            failed.append(demo)
            tail = (proc.stderr.strip().splitlines() or ["<无输出>"])[-1][:120]
            print(f"{demo:<14}{'FAIL':<6}无结论 exit={proc.returncode} {tail}")
            continue
        if payload["ok"]:
            passed += 1
            print(f"{demo:<14}{'PASS':<6}roots={payload['roots']}")
        else:
            failed.append(demo)
            print(f"{demo:<14}{'FAIL':<6}{payload['reason']}")

    total = len(targets)
    print("-" * 62)
    print(f"合计 {total} · PASS {passed} · FAIL {len(failed)}"
          + (f" · 失败项 {failed}" if failed else ""))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
