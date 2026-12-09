# src/pyside_orbit/store/errors.py
"""NovaStore 的异常族。

分层原则：**能早失败的一律在注册期/首次实例化抛**，运行时只保留两类异常 ——
「对象已销毁」与「写了不存在的字段」，因为这两类都是调用方的明确编程错误，
静默接受只会把问题推到界面层（界面显示旧值，最难查）。
"""
from __future__ import annotations


class StoreError(Exception):
    """NovaStore 异常基类。"""


class StoreRegistrationError(StoreError):
    """注册期错误：store id 重复、循环依赖、依赖指向不存在的字段、保留名冲突。"""


class FieldViolation(StoreError, AttributeError):  # noqa: N818 - 与 StoreError 族的 xxxError 命名区分「违规」语义
    """字段面违规：写未声明字段、写 computed、写保留名。

    同时继承 ``AttributeError``，让 ``hasattr`` / 常规属性访问语义保持正常
    （Python 生态里「没有这个属性」就是 ``AttributeError``）。
    """


class StoreDisposedError(StoreError, RuntimeError):
    """``dispose()`` 之后再访问 store。

    继承 ``RuntimeError``：这类错误不该被 ``except AttributeError`` 顺手吞掉。
    """
