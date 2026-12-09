# src/pyside_orbit/db/errors.py
# 数据层异常族：上层只认这几类，不必 import sqlite3 / sqlalchemy。
"""数据层异常。

为什么单独成文件而不是散在各处：``config.py`` 与 ``driver.py`` 互相需要同一套异常，
而 "配置非法" 必须能在**拿到驱动之前**就抛出来（URL 写错时不该先 import 驱动）。
异常族独立后，两个模块都单向依赖它，没有环。
"""
from __future__ import annotations


class NovaDbError(RuntimeError):
    """数据层异常基类。"""


class NovaDbConfigError(NovaDbError, ValueError):
    """配置非法（URL 形态、驱动选择、PRAGMA 值）。"""


class NovaDbIntegrityError(NovaDbError):
    """约束冲突（唯一键、外键、非空）。

    单独立类是为了让桥接层能把"工号已存在"这类**业务可读文案**与真故障区分开：
    约束冲突是用户输入问题，不是系统故障，不该弹"程序内部错误"。
    """


class NovaDbOperationalError(NovaDbError):
    """连接/锁/磁盘等运行期故障——可重试或需人工介入。"""


class NovaMigrationError(NovaDbError):
    """迁移失败（版本乱序、语句报错）。

    语义保证：一个迁移版本要么完整生效并记账，要么整体回滚且不记账 —— 不存在
    "迁移了一半"的库。
    """
