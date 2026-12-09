# src/pyside_orbit/models/__init__.py
"""``pyside_orbit.models`` —— 企业级旗舰栈 · 第 3 层：模型层（Qt 视图模型）。

**只依赖 PySide6。** 不 import ``db``、不 import ``repositories``、不知道 SQL 与连接。

::

    from pyside_orbit.models import NovaDeltaSet, NovaRecordModel

    model = NovaRecordModel(["title", "done", "prio"], key_field="id", page_size=100)
    model.moreRequested.connect(load_page_async)     # 桥接层接住，异步拉一页
    model.setField(0, "done", 1)                     # 只重绘这一行

模块分工：

===============  ==========================================================
``delta``        未提交改动集（新增 / 字段级修改 / 删除，含撤销语义）
``record_model`` 分页懒加载 + 单行刷新 + 状态角色的列表模型
===============  ==========================================================

依赖方向：``.delta`` 只额外依赖 ``repositories.base`` 的 ``KEY_FIELD`` 常量（一个
字符串字面量级依赖，为了三种状态同构：内存态 = 落盘态 = 提交态）。
"""
from .delta import (
    STATUS_CLEAN,
    STATUS_CREATED,
    STATUS_DELETED,
    STATUS_LABELS,
    STATUS_UPDATED,
    NovaDeltaSet,
)
from .record_model import NovaRecordModel, NovaRecordRoles, PageLoader

__all__ = [
    "STATUS_CLEAN",
    "STATUS_CREATED",
    "STATUS_DELETED",
    "STATUS_LABELS",
    "STATUS_UPDATED",
    "NovaDeltaSet",
    "NovaRecordModel",
    "NovaRecordRoles",
    "PageLoader",
]
