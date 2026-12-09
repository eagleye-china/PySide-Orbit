# src/pyside_orbit/runtime/__init__.py
"""``pyside_orbit.runtime`` —— 企业级旗舰栈 · 第 6 层：运行期安全与诊断。

**唯一在"正常流程之外"运行的包。** 它不参与业务，只在出事的瞬间把现场留下来。

::

    from pyside_orbit.runtime import install_crash_guard, diagnostics

    guard = install_crash_guard(log_dir="logs", app_name="myapp")   # QApplication 之前
    app = QApplication(sys.argv)
    ...
    print(diagnostics())        # 用户报障时的一键环境快照

模块分工：

================  ==========================================================
``crashguard``    三钩子兜底（sys / threading / Qt）+ 滚动崩溃日志 + 诊断快照
================  ==========================================================
"""
from .crashguard import NovaCrashGuard, NovaCrashRecord, diagnostics, install_crash_guard

__all__ = ["NovaCrashGuard", "NovaCrashRecord", "diagnostics", "install_crash_guard"]
