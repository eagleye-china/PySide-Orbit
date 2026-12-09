# src/pyside_orbit/runtime/crashguard.py
# 运行期安全层：三钩子兜底 + 崩溃日志 + 诊断快照。
"""``install_crash_guard`` —— 让"程序莫名其妙没了"变成一条可读的日志。

## 为什么一个钩子不够

Python 的未捕获异常有三条完全不同的出口，**互不覆盖**：

=====================  ============================================================
``sys.excepthook``     主线程（含 Qt 事件循环里槽函数的异常，PySide6 会转给它）
``threading.excepthook`` ``threading.Thread`` 里逃出来的异常
Qt 消息处理器          QML 运行期错误、Qt 内部警告（``qWarning`` 那一类）
=====================  ============================================================

而 ``QThreadPool`` 用的既不是主线程也不是 ``threading.Thread`` —— 它的异常
**四条路都不走**，只能由 ``workers.NovaTask.run`` 自己 try/except 接住（已做）。
所以一个"旗舰级"的兜底必须至少覆盖上面三条，并把它们汇进同一个日志文件：
否则用户报"闪退"时你手上什么都没有。

## 顺序很重要

``sys.excepthook`` 必须在 ``QApplication`` **创建之前**装好：Qt 初始化阶段的异常
同样走这个钩子，装晚了就漏掉启动期的崩溃（而启动期恰恰是环境问题最集中的时候）。

## 它能做与不能做

能：记录完整堆栈、写滚动日志、回调宿主弹提示、导出诊断快照（版本/平台/驱动状态）。
**不能**：恢复界面状态。异常发生处之后的代码不会执行，按钮会卡在 loading ——
所以每个 Slot 仍需自己的 ``try/except``（``bridge/facade.py`` 已逐槽收口）。
"""
from __future__ import annotations

import logging
import logging.handlers
import os
import platform
import sys
import threading
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

log = logging.getLogger("pyside_orbit.runtime")

_qt_handler_ref: Any = None        # 必须模块级持有：Qt 只存裸函数指针，GC 后就野指针


@dataclass(frozen=True)
class NovaCrashRecord:
    """一次崩溃的结构化描述。"""

    when: str
    source: str          # main / thread / qt / manual
    type: str
    message: str
    traceback: str
    thread: str = ""

    def brief(self) -> str:
        return f"[{self.source}] {self.type}: {self.message}"


class NovaCrashGuard:
    """安装/卸载崩溃兜底。通常用 :func:`install_crash_guard` 一行搞定。"""

    def __init__(self, *, log_dir: str | Path | None = None, app_name: str = "pyside-orbit",
                 on_error: Callable[[NovaCrashRecord], None] | None = None,
                 install_qt_handler: bool = True, max_bytes: int = 5 * 1024 * 1024,
                 backup_count: int = 3) -> None:
        self.app_name = app_name
        self.log_dir = Path(log_dir) if log_dir else Path.cwd() / "logs"
        self.on_error = on_error
        self.install_qt_handler = install_qt_handler
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self._installed = False
        self._prev_sys_hook: Any = None
        self._prev_thread_hook: Any = None
        self._handler: logging.Handler | None = None
        self.records: list[NovaCrashRecord] = []

    # ── 生命周期 ─────────────────────────────────────────────────
    def install(self) -> NovaCrashGuard:
        if self._installed:
            return self
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._handler = logging.handlers.RotatingFileHandler(
            self.log_path, maxBytes=self.max_bytes, backupCount=self.backup_count,
            encoding="utf-8",
        )
        self._handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)-8s %(name)s | %(message)s"))
        log.addHandler(self._handler)
        log.setLevel(logging.INFO)

        self._prev_sys_hook = sys.excepthook
        self._prev_thread_hook = getattr(threading, "excepthook", None)
        sys.excepthook = self._sys_hook
        threading.excepthook = self._thread_hook
        if self.install_qt_handler:
            self._install_qt()
        self._installed = True
        log.info("崩溃兜底已安装 → %s", self.log_path)
        return self

    def uninstall(self) -> None:
        if not self._installed:
            return
        if self._prev_sys_hook is not None:
            sys.excepthook = self._prev_sys_hook
        if self._prev_thread_hook is not None:
            threading.excepthook = self._prev_thread_hook
        if self._handler is not None:
            log.removeHandler(self._handler)
            self._handler.close()
            self._handler = None
        self._installed = False

    def __enter__(self) -> NovaCrashGuard:
        return self.install()

    def __exit__(self, *exc: object) -> None:
        self.uninstall()

    @property
    def log_path(self) -> Path:
        return self.log_dir / f"{self.app_name}-crash.log"

    # ── 三个钩子 ─────────────────────────────────────────────────
    def _sys_hook(self, exc_type, exc_value, exc_tb) -> None:  # noqa: ANN001 - 钩子签名
        if issubclass(exc_type, KeyboardInterrupt):
            # Ctrl+C 是用户意图，不算崩溃（但仍走原钩子让进程正常退出）
            if self._prev_sys_hook is not None:
                self._prev_sys_hook(exc_type, exc_value, exc_tb)
            return
        self._report(NovaCrashRecord(
            when=_now(), source="main", type=exc_type.__name__, message=str(exc_value),
            traceback="".join(traceback.format_exception(exc_type, exc_value, exc_tb)),
            thread=threading.current_thread().name,
        ))

    def _thread_hook(self, args) -> None:  # noqa: ANN001 - ThreadingExcepthookArgs
        thread = getattr(args, "thread", None)
        self._report(NovaCrashRecord(
            when=_now(), source="thread",
            type=getattr(args.exc_type, "__name__", "Exception"),
            message=str(args.exc_value),
            traceback="".join(traceback.format_exception(
                args.exc_type, args.exc_value, args.exc_traceback)),
            thread=getattr(thread, "name", "?"),
        ))

    def _install_qt(self) -> None:
        global _qt_handler_ref
        try:
            from PySide6.QtCore import QtMsgType, qInstallMessageHandler
        except ImportError:  # pragma: no cover - 非 Qt 宿主
            return
        level_of = {
            QtMsgType.QtWarningMsg: logging.WARNING,
            QtMsgType.QtCriticalMsg: logging.ERROR,
            QtMsgType.QtFatalMsg: logging.CRITICAL,
        }
        guard = self

        def handler(mode, context, message):  # noqa: ANN001 - Qt 回调签名
            level = level_of.get(mode)
            if level is None:
                return
            where = getattr(context, "file", "") or ""
            log.log(level, "QML/Qt: %s%s", message,
                    f" ({where}:{getattr(context, 'line', 0)})" if where else "")
            if mode == QtMsgType.QtFatalMsg:
                guard._report(NovaCrashRecord(
                    when=_now(), source="qt", type="QtFatalMsg", message=str(message),
                    traceback="", thread="gui"))

        _qt_handler_ref = handler        # 防止被 GC 后 Qt 调野指针
        qInstallMessageHandler(handler)

    # ── 上报 ─────────────────────────────────────────────────────
    def _report(self, record: NovaCrashRecord) -> None:
        self.records.append(record)
        log.critical("%s\n%s", record.brief(), record.traceback)
        if self.on_error is not None:
            try:
                self.on_error(record)
            except Exception:  # noqa: BLE001 - 兜底的兜底
                log.exception("崩溃回调自身抛错")
        else:
            # 没给回调时把摘要打到 stderr：终端启动至少看得见
            print(f"\n!! {record.brief()}\n{record.traceback}", file=sys.stderr)

    @property
    def installed(self) -> bool:
        return self._installed


def install_crash_guard(*, log_dir: str | Path | None = None, app_name: str = "pyside-orbit",
                        on_error: Callable[[NovaCrashRecord], None] | None = None,
                        install_qt_handler: bool = True) -> NovaCrashGuard:
    """一行安装三钩子兜底。**请在创建 QApplication 之前调用。**"""
    return NovaCrashGuard(
        log_dir=log_dir, app_name=app_name, on_error=on_error,
        install_qt_handler=install_qt_handler,
    ).install()


def diagnostics(extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """采集环境快照（用户报障时让它一键提供这个，比来回问十句有效）。"""
    data: dict[str, Any] = {
        "when": _now(),
        "python": sys.version.split()[0],
        "executable": sys.executable,
        "platform": platform.platform(),
        "machine": platform.machine(),
        "cwd": os.getcwd(),
        "pid": os.getpid(),
    }
    try:
        import PySide6

        data["pyside6"] = PySide6.__version__
    except ImportError:  # pragma: no cover
        data["pyside6"] = None
    try:
        import pyside_orbit

        data["pyside_orbit"] = pyside_orbit.__version__
    except Exception:  # noqa: BLE001 - 循环 import 期间调用也不该炸
        data["pyside_orbit"] = None
    if extra:
        data.update(extra)
    return data


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
