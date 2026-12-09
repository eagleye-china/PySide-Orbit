"""购物车 demo · 离屏自检（手工验收 / 门禁用，不属于 pytest）。

运行::

    QT_QPA_PLATFORM=offscreen python examples/store/cart/verify_offscreen.py

判据：
  1. ``main.qml`` 能真加载，有根对象；
  2. 初始绑定正确（合计 ¥0.00 / 共 0 件）；
  3. ``cart.add()`` 后 QML 的 **computed 绑定**（合计）与列表长度同步刷新
     —— 这一条专门锁 `patch` 的两段式补发（叶子 + computed），缺一段就定格；
  4. ``cart.reset()`` 后回到初值；
  5. Qt 消息流里没有 QML 级错误。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

DEMO_DIR = Path(__file__).resolve().parent
REPO_ROOT = next(p for p in (DEMO_DIR, *DEMO_DIR.parents)
                 if (p / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit").is_dir())
for _p in (REPO_ROOT / "src", DEMO_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from PySide6.QtCore import QObject, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from pyside_orbit import init_orbit  # noqa: E402
from store import CartStore  # noqa: E402

MESSAGES: list[str] = []
BAD_MARKERS = ("TypeError", "ReferenceError", "is not defined", "Unable to assign", "Cannot assign")


def _capture(_mode, _ctx, message: str) -> None:
    MESSAGES.append(message)


def main() -> int:
    app = QGuiApplication(sys.argv)
    qInstallMessageHandler(_capture)

    cart = CartStore()
    engine = QQmlApplicationEngine()
    init_orbit(engine)
    engine.rootContext().setContextProperty("cart", cart)
    engine.load(str(DEMO_DIR / "main.qml"))
    if not engine.rootObjects():
        print("FAIL  main.qml 加载失败:", engine.errorString() if hasattr(engine, "errorString") else "")
        return 1

    root = engine.rootObjects()[0]
    total = root.findChild(QObject, "totalLabel")
    count = root.findChild(QObject, "countLabel")
    if total is None or count is None:
        print("FAIL  找不到 totalLabel / countLabel")
        return 1

    checks: list[tuple[str, bool, str]] = []

    app.processEvents()
    checks.append(("初始合计", total.property("text") == "合计 ¥0.00（含税 6%）", total.property("text")))
    checks.append(("初始件数", count.property("text") == "共 0 件", count.property("text")))

    cart.add(19.9)
    cart.add(10.0)
    app.processEvents()
    checks.append(("两件合计", total.property("text") == "合计 ¥31.69（含税 6%）", total.property("text")))
    checks.append(("两件计数", count.property("text") == "共 2 件", count.property("text")))

    cart.reset()
    app.processEvents()
    checks.append(("重置后合计", total.property("text") == "合计 ¥0.00（含税 6%）", total.property("text")))

    bad = [m for m in MESSAGES if any(marker in m for marker in BAD_MARKERS)]
    checks.append(("QML 无错误", not bad, str(bad[:3])))

    for name, ok, detail in checks:
        print(f"{'PASS' if ok else 'FAIL'}  {name:10s} {detail}")
    return 0 if all(ok for _, ok, _ in checks) else 1



if __name__ == "__main__":
    raise SystemExit(main())
