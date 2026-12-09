# src/pyside_orbit/workers/__init__.py
"""``pyside_orbit.workers`` —— 企业级旗舰栈 · 第 4 层：异步层。

**唯一知道"线程"的包。** 上层只 ``submit``，不碰 ``QRunnable``、不碰幕等。

::

    from pyside_orbit.workers import NovaTaskPool, run_in_uow

    pool = NovaTaskPool(database=db, max_threads=4)
    pool.submit(run_in_uow(db, repo.apply_delta, payload, actor="zhang"),
                on_done=model.commitSucceeded,
                on_error=lambda e: win.toast(e.brief()))

模块分工：

==========  ==========================================================
``task``    NovaTask / NovaTaskSignals / NovaTaskPool / run_in_uow
==========  ==========================================================

三个已根治的坑（详见 ``task.py`` 模块文档）：QRunnable 的 Python 引用、
工作线程异常回传、线程复用导致的脏连接。
"""
from .task import (
    NovaTask,
    NovaTaskCancelledError,
    NovaTaskError,
    NovaTaskPool,
    NovaTaskRejectedError,
    NovaTaskSignals,
    run_in_uow,
)

__all__ = [
    "NovaTask",
    "NovaTaskCancelledError",
    "NovaTaskError",
    "NovaTaskPool",
    "NovaTaskRejectedError",
    "NovaTaskSignals",
    "run_in_uow",
]
