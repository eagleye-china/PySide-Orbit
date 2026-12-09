# tests/conftest.py
# 旗舰栈测试公共夹具：Qt 事件循环、事件泵、临时库。
"""企业级旗舰栈测试的公共设施。

两件事：

1. **``src`` 直接进 ``sys.path``**：测试跑在源码树上，不依赖 editable 安装的
   元数据（本仓 pyproject 的版本字面与 ``__about__`` 历史上不一致，靠安装反而
   会读到旧代码）。
2. **事件泵 ``pump``**：桥接层与线程池的产物是跨线程 queued signal，不转事件
   循环永远等不到回调。``pump`` 把"等信号"写成一行，避免每个测试里手搓
   ``while + sleep + processEvents``。
"""
from __future__ import annotations

import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


@pytest.fixture(scope="session")
def qt_app():
    """整个会话共用一个 ``QCoreApplication``（Qt 不允许创建第二个）。

    用 ``QCoreApplication`` 而非 ``QGuiApplication``：模型/线程池/桥接层都不碰
    窗口系统，离屏跑更快，也不会被图形栈的 DLL 污染影响（坑位 49）。
    """
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication.instance() or QCoreApplication([])
    yield app


@pytest.fixture
def pump(qt_app):
    """等待条件成立（期间持续转事件循环）。超时抛 AssertionError 并带上下文。"""

    def _pump(condition: Callable[[], bool], timeout: float = 5.0, label: str = "") -> None:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            qt_app.processEvents()
            if condition():
                return
            time.sleep(0.005)
        qt_app.processEvents()
        raise AssertionError(f"等待超时（{timeout}s）：{label or condition}")

    return _pump
