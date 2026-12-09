"""购物车 demo · 入口。

运行::

    python examples/store/cart/run.py
"""
from __future__ import annotations

import sys
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent
REPO_ROOT = next(p for p in (DEMO_DIR, *DEMO_DIR.parents)
                 if (p / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit").is_dir())
for _p in (REPO_ROOT / "src", DEMO_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from pyside_orbit import init_orbit  # noqa: E402
from store import CartStore  # noqa: E402


def build_engine(app: QGuiApplication) -> QQmlApplicationEngine:  # noqa: ARG001 - 保留对称签名
    engine = QQmlApplicationEngine()
    init_orbit(engine)
    engine.rootContext().setContextProperty("cart", CartStore())
    engine.load(str(DEMO_DIR / "main.qml"))
    if not engine.rootObjects():
        raise SystemExit("main.qml 加载失败")
    return engine


def main() -> int:
    app = QGuiApplication(sys.argv)
    build_engine(app)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
