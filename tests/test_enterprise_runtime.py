# tests/test_enterprise_runtime.py
# 旗舰栈 · 运行期安全：三钩子安装/恢复、崩溃日志、诊断快照。
"""运行期安全验收。

判据只有两条，但都关键：

* **装上就要真接管**（主线程 / threading 两条路径的异常都能落到同一个日志文件）；
* **卸下就要真还原**（不能把宿主的 excepthook 弄丢 —— 组件库不该留残影）。
"""
from __future__ import annotations

import sys
import threading

import pytest

from pyside_orbit.runtime import NovaCrashGuard, diagnostics, install_crash_guard


@pytest.fixture
def guard(tmp_path):
    g = NovaCrashGuard(log_dir=tmp_path / "logs", app_name="orbit-test",
                       install_qt_handler=False)
    yield g
    g.uninstall()


def test_install_takes_over_and_uninstall_restores(guard) -> None:
    before = sys.excepthook
    guard.install()
    assert sys.excepthook is not before
    guard.uninstall()
    assert sys.excepthook is before


def test_main_thread_exception_is_logged(guard) -> None:
    seen: list[str] = []
    guard.on_error = lambda record: seen.append(record.type)
    guard.install()

    try:
        raise ValueError("主线程炸了")
    except ValueError:
        sys.excepthook(*sys.exc_info())

    assert seen == ["ValueError"]
    text = guard.log_path.read_text(encoding="utf-8")
    assert "ValueError" in text and "主线程炸了" in text
    assert "Traceback" in text


def test_thread_exception_is_logged(guard) -> None:
    seen: list[str] = []
    guard.on_error = lambda record: seen.append(record.type)
    guard.install()

    def boom() -> None:
        raise KeyError("线程里炸了")

    t = threading.Thread(target=boom, name="worker-1")
    t.start()
    t.join()

    assert seen == ["KeyError"]
    text = guard.log_path.read_text(encoding="utf-8")
    assert "KeyError" in text and "线程里炸了" in text


def test_keyboard_interrupt_is_not_treated_as_crash(tmp_path) -> None:
    prev = sys.excepthook
    g = NovaCrashGuard(log_dir=tmp_path / "l", install_qt_handler=False)
    seen: list[str] = []
    g.on_error = lambda record: seen.append(record.type)
    g.install()
    try:
        try:
            raise KeyboardInterrupt
        except KeyboardInterrupt:
            sys.excepthook(*sys.exc_info())
        assert seen == []
    finally:
        g.uninstall()
        sys.excepthook = prev


def test_records_are_accumulated(guard) -> None:
    guard.on_error = lambda record: None
    guard.install()
    for exc in (ValueError("a"), RuntimeError("b")):
        try:
            raise exc
        except Exception:  # noqa: BLE001
            sys.excepthook(*sys.exc_info())
    assert [r.type for r in guard.records] == ["ValueError", "RuntimeError"]
    assert all(r.source == "main" for r in guard.records)


def test_context_manager_form(guard) -> None:
    with guard as g:
        assert g.installed is True
    assert guard.installed is False


def test_install_twice_is_idempotent(guard) -> None:
    guard.install()
    hook = sys.excepthook
    guard.install()
    assert sys.excepthook is hook


def test_diagnostics_has_expected_keys() -> None:
    data = diagnostics({"db": "sqlite"})
    for key in ("python", "platform", "pyside6", "pyside_orbit", "pid", "when"):
        assert key in data, key
    assert data["db"] == "sqlite"
    assert data["pyside_orbit"] == "0.3.0"


def test_install_crash_guard_helper(tmp_path) -> None:
    g = install_crash_guard(log_dir=tmp_path / "logs", install_qt_handler=False)
    try:
        assert g.installed and g.log_path.parent.is_dir()
    finally:
        g.uninstall()
