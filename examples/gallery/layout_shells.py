# examples/gallery/layout_shells.py
# 提升组合壳独立画廊启动入口：python examples/gallery/layout_shells.py
"""13 项提升组合壳独立预览画廊（组合宪法 0.2.0 Gallery 门禁）。

T57（2026-12-09）：13 个提升组合壳实现迁入 pyside-orbit 后，画廊随实现落位本库；
nova 侧 examples/gallery/layout_shells.py 只留 10 个布局原语。
"""
import sys
from pathlib import Path

from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine

from pyside_orbit import init_orbit

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    app = QGuiApplication(sys.argv)
    app.setApplicationName("pyside-orbit-shells")

    engine = QQmlApplicationEngine()
    init_orbit(engine)

    icons_dir = ROOT / "icons"
    if icons_dir.is_dir():
        engine.rootContext().setContextProperty("novaIconLocalRoot", icons_dir.as_uri())

    qml_file = Path(__file__).resolve().parent / "layout_shells.qml"
    engine.load(str(qml_file))
    if not engine.rootObjects():
        return 1
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
