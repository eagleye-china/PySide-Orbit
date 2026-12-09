# src/pyside_orbit/bridge/__init__.py
"""``pyside_orbit.bridge`` —— 企业级旗舰栈 · 第 5 层：桥接层（QML ↔ Python 门面）。

**只编排。** 不写 SQL、不 import 驱动、不持有会话、不开事务（事务在工作线程里由
``run_in_uow`` 开）。它的全部工作是：接住请求 → 校验 → 派给线程池 → 喂回模型 → 发信号。

::

    from pyside_orbit.bridge import NovaEntityFacade, NovaField, NovaValidator

    facade = NovaEntityFacade(
        db, tasks, columns=("title", "done", "prio"), page_size=100,
        validator=NovaValidator([NovaField("title", str, required=True, max_length=80)]),
        actor="zhang", scope="taskboard", pending_store=store,
    )
    engine.rootContext().setContextProperty("facade", facade)
    facade.bootstrap()

模块分工：

==============  ==========================================================
``facade``      ``NovaEntityFacade``（QML 看到的那个对象）
``validators``  入口校验（Pydantic 或零依赖字段声明）
==============  ==========================================================
"""
from .facade import NovaEntityFacade
from .validators import NovaField, NovaValidation, NovaValidator

__all__ = ["NovaEntityFacade", "NovaField", "NovaValidation", "NovaValidator"]
