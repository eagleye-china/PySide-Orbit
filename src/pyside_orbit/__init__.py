# -*- coding: utf-8 -*-
"""pyside-orbit —— pyside-nova 的提升库（Prescient 组合壳 / AI 智能工作台）。

依赖 pyside-nova 作为底层（Nova.Controls / Nova.Services / Nova.Design 提供令牌与原子组件）；
本库只承载超越 Quasar 对标范畴的自研提升组件。

快速开始::

    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlApplicationEngine
    from pyside_orbit import init_orbit

    app = QGuiApplication(sys.argv)
    engine = QQmlApplicationEngine()
    init_orbit(engine)         # 自动接入 nova 底层 + 注册 orbit QML 导入路径
    engine.load("main.qml")    # QML 中: import Nova.Orbit

QML 模块::

    import Nova.Orbit   # NovaAgent / NovaDE / NovaCopilot / NovaChat / NovaKiosk ... 13 提升组合壳
                        # + NovaDataGrid / NovaSegmented 提升控件

企业级旗舰栈（0.3.0 起，Python 侧）::

    from pyside_orbit import ENTERPRISE_LAYERS        # 六层：db/repositories/models/workers/bridge/runtime
    from pyside_orbit.db import NovaDatabase           # 数据层（唯一知道连接串）
    from pyside_orbit.repositories import NovaRepository
    from pyside_orbit.models import NovaRecordModel    # 只依赖 PySide6
    from pyside_orbit.workers import NovaTaskPool      # 唯一知道线程
    from pyside_orbit.bridge import NovaEntityFacade   # 只编排
    from pyside_orbit.runtime import install_crash_guard

分层是单向的，且由 ``tests/test_enterprise_layering.py`` 用 AST 静态守护；
完整方案见 ``docs/ENTERPRISE_STACK.md``。

**注意**：本模块不 import 上述子包 —— 纯 QML 用法不该为数据层付出导入成本，
装了库但没装 sqlalchemy 的宿主也不该在 ``import pyside_orbit`` 时就炸。
"""
from pathlib import Path

from .__about__ import __title__, __version__

__all__ = ["__title__", "__version__", "init_orbit", "QML_ROOT",
           "ORBIT_COMPONENTS", "ORBIT_CONTROLS", "ENTERPRISE_LAYERS"]

# QML 模块根目录（qml/Nova/Orbit）；统一正斜杠跨平台一致。
QML_ROOT = (Path(__file__).resolve().parent / "qml").as_posix()

# 13 个提升组合壳（从 pyside-nova LayoutShell 跨库迁入；W/M 留 nova 属 App Extensions）
ORBIT_COMPONENTS = (
    "NovaSetupWizard", "NovaDesktop", "NovaMobile", "NovaFlexLayout",
    "NovaChat", "NovaAgent", "NovaDE", "NovaCopilot", "NovaOrbit",
    "NovaIncubator", "NovaAIReport", "NovaKiosk", "NovaSmart",
)

# T58（2026-12-09）提升控件：自 nova `Nova.Controls` 迁入，除 QML 真身外还带 Python 数据层
# （`pyside_orbit.datagrid`）。组合壳讲「布局骨架」，控件讲「数据面能力」，台账分开列。
ORBIT_CONTROLS = ("NovaDataGrid", "NovaSegmented")

# 0.3.0 企业级旗舰栈：六层业务包 + 0.4.0 新增的 store 视图态叶子包，依赖方向单向。
# 这里只列名字不 import —— 保持 `import pyside_orbit` 的零成本。
ENTERPRISE_LAYERS = ("db", "repositories", "models", "workers", "bridge", "runtime", "store")


def init_orbit(engine) -> None:
    """把 orbit 的 QML 模块注册到引擎，使 ``import Nova.Orbit`` 生效。

    自动先接入 pyside-nova 底层（nova 的 Controls/Services/Design 令牌与原子组件、
    qrc:/icons 资源）：本库 14 组件（13 组合壳 + NovaDataGrid）全部 import
    Nova.Controls/Services/Design，
    应用身份图标（qrc:/icons/app-*，13 项）由本库自身 resources.qrc 注册，不再依赖 nova 同名资源。

    Args:
        engine: ``QQmlEngine`` 或 ``QQmlApplicationEngine`` 实例。
    """
    # 1) 底层 nova：QML 导入路径 + qrc 资源 + NovaRuntime 单例 + 输入模态过滤器
    try:
        from pyside_nova import init_nova
    except ImportError as exc:  # pragma: no cover - 缺底层时给出明确指引
        raise RuntimeError(
            "pyside-orbit 依赖 pyside-nova 作为底层：请先安装并 init_nova。"
        ) from exc
    init_nova(engine)

    # 2) orbit 自身静态资源：13 个提升组合壳的应用身份图标（qrc:/icons/app-*），导入即注册
    from .resources import resources_rc  # noqa: F401

    # 3) orbit 自身 QML 导入路径（Nova.Orbit 模块）
    engine.addImportPath(QML_ROOT)
