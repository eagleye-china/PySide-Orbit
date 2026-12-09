# src/pyside_orbit/workers/task.py
# 异步层：QThreadPool + 异常回传 + 连接清理。
"""``NovaTask`` / ``NovaTaskPool`` —— 把数据库 I/O 赶出 GUI 线程，且**不丢异常**。

## 三个必须解决的坑（都是踩过的）

**坑 1：QRunnable 的 Python 对象会被提前回收。**
``pool.start(runnable)`` 之后，C++ 侧只持有 runnable 的裸指针，Python 包装对象的
引用计数归零就会被 GC —— 工作线程随后访问 ``self.signals`` 时直接崩在 C++ 层
（有时表现为 ``0xc0000374`` 堆损坏，极难定位）。所以池必须**自己持有一份引用**，
任务结束后再释放（见 ``_live``）。

**坑 2：``sys.excepthook`` 抓不到工作线程的异常。**
``sys.excepthook`` 只处理主线程未捕获异常；``threading.excepthook`` 管 ``threading``
创建的线程；而 ``QThreadPool`` 用的是 Qt 自己的线程 —— 两者都不管。异常会在
``QRunnable.run`` 里静默消失（PySide6 多数情况只是打印一行）。**唯一可靠的
办法是 run() 里自己 try/except 并 emit 出去**，本模块就是这么做的。

**坑 3：线程复用会带上上一轮的会话/事务。**
QThreadPool 的线程是复用的。上一轮任务里若开着事务没关、或连接里残留脏状态，
下一轮任务会莫名其妙拿到它（典型症状：别人的改动出现在自己的事务里、或
"database is locked" 随机出现）。所以任务收尾**必须**释放线程本地连接 ——
``database`` 注入后由 ``run()`` 的 finally 保证。

## 用法

::

    pool = NovaTaskPool(database=db, max_threads=4)
    pool.submit(load_page, offset, limit,
                on_done=model.appendPage, on_error=lambda e: win.toast(e.message))

``fn`` 若声明了名为 ``task`` 的形参，会自动注入当前 :class:`NovaTask`，
可用于 ``task.report(50, "读取中")`` 与 ``task.is_cancelled`` 协作式取消。
"""
from __future__ import annotations

import contextlib
import inspect
import logging
import os
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

from ..db import NovaDatabase

log = logging.getLogger("pyside_orbit.workers")


class NovaTaskRejectedError(RuntimeError):
    """队列已满 / 池已关闭 —— 拒绝新任务（防 UI 连点造成任务堆积）。"""


class NovaTaskCancelledError(RuntimeError):
    """任务在开始前被取消。"""


@dataclass(frozen=True)
class NovaTaskError:
    """一次失败的结构化描述（可安全跨线程、可直接显示、可落日志）。"""

    type: str
    message: str
    traceback: str

    def __str__(self) -> str:
        return f"{self.type}: {self.message}"

    def brief(self) -> str:
        """给用户看的一行（不含堆栈）。"""
        return self.message.splitlines()[0] if self.message else self.type


class NovaTaskSignals(QObject):
    """任务信号载体（QRunnable 不是 QObject，信号必须挂在伴生对象上）。"""

    started = Signal()
    finished = Signal(object)
    failed = Signal(object)      # NovaTaskError
    progress = Signal(int, str)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)


class NovaTask(QRunnable):
    """一个可取消、可报进度、异常必定回传的线程池任务。"""

    def __init__(self, fn: Callable[..., Any], *args: Any, name: str = "",
                 **kwargs: Any) -> None:
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs
        self.name = name or getattr(fn, "__name__", "task")
        self.signals = NovaTaskSignals()
        self._cancel = threading.Event()
        self.setAutoDelete(True)

    # ── 取消与进度（协作式） ─────────────────────────────────────
    @property
    def is_cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self) -> None:
        """请求取消；``fn`` 需自行检查 ``task.is_cancelled`` 才能提前退出。"""
        self._cancel.set()

    def report(self, percent: int, message: str = "") -> None:
        self.signals.progress.emit(max(0, min(100, int(percent))), message)

    # ── 执行 ─────────────────────────────────────────────────────
    def run(self) -> None:  # noqa: D401 - Qt 回调
        if self.is_cancelled:
            self.signals.failed.emit(
                NovaTaskError("Cancelled", f"任务「{self.name}」已取消", "")
            )
            return
        self.signals.started.emit()
        try:
            result = self.fn(*self.args, **self.kwargs)
        except BaseException as exc:  # noqa: BLE001 - 线程内异常必须转信号，不能逃逸
            self.signals.failed.emit(
                NovaTaskError(type(exc).__name__, str(exc), traceback.format_exc())
            )
            return
        self.signals.finished.emit(result)


class NovaTaskPool(QObject):
    """受管线程池。

    Args:
        max_threads: 并发线程数；0 = ``max(2, CPU-1)``（留一个核给界面）。
        database: 注入后，每个任务收尾自动释放该线程的连接（坑 3）。
        queue_limit: 在飞任务上限，超过即拒绝（默认 64）。
        parent: Qt 父对象。
    """

    def __init__(self, max_threads: int = 0, *, database: NovaDatabase | None = None,
                 queue_limit: int = 64, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._pool = QThreadPool(self)
        if max_threads > 0:
            self._pool.setMaxThreadCount(max_threads)
        else:
            self._pool.setMaxThreadCount(max(2, (os.cpu_count() or 4) - 1))
        self._db = database
        self._limit = max(1, queue_limit)
        self._live: set[NovaTask] = set()
        self._lock = threading.Lock()
        self._closed = False

    # ── 属性 ─────────────────────────────────────────────────────
    @property
    def active(self) -> int:
        return len(self._live)

    @property
    def max_threads(self) -> int:
        return self._pool.maxThreadCount()

    def __len__(self) -> int:
        return len(self._live)

    # ── 提交 ─────────────────────────────────────────────────────
    def submit(self, fn: Callable[..., Any], *args: Any, on_done: Callable[[Any], None] | None = None,
               on_error: Callable[[NovaTaskError], None] | None = None,
               on_progress: Callable[[int, str], None] | None = None,
               name: str = "", **kwargs: Any) -> NovaTask:
        """提交任务；返回句柄（可用于 ``cancel()``）。"""
        if self._closed:
            raise NovaTaskRejectedError("线程池已关闭")
        with self._lock:
            if len(self._live) >= self._limit:
                raise NovaTaskRejectedError(f"任务队列已满（上限 {self._limit}），请稍后再试")
        wants_task = _accepts_keyword(fn, "task")
        if wants_task:
            kwargs.setdefault("task", None)
        task = NovaTask(fn, *args, name=name, **kwargs)
        if wants_task and task.kwargs.get("task") is None:
            task.kwargs["task"] = task

        if on_done is not None:
            task.signals.finished.connect(on_done)
        if on_error is not None:
            task.signals.failed.connect(on_error)
        if on_progress is not None:
            task.signals.progress.connect(on_progress)

        # 坑 1：自持引用；任务结束（成功/失败）后释放。
        task.signals.finished.connect(lambda _r, t=task: self._retire(t))
        task.signals.failed.connect(lambda _e, t=task: self._retire(t))
        with self._lock:
            self._live.add(task)
        self._pool.start(task)
        return task

    def submit_blocking(self, fn: Callable[..., Any], *args: Any, timeout_ms: int = -1,
                        **kwargs: Any) -> Any:
        """同步等待一个任务（**仅供测试/脚本**；GUI 线程里绝不能用）。

        实现上必须边等边转事件循环：跨线程信号是 queued 的，光 ``Event.wait()``
        会让回调永远排不到队 —— 那是死锁，不是"慢"。
        """
        from PySide6.QtCore import QCoreApplication

        box: dict[str, Any] = {}
        done = threading.Event()

        def _ok(result: Any) -> None:
            box["result"] = result
            done.set()

        def _err(error: NovaTaskError) -> None:
            box["error"] = error
            done.set()

        self.submit(fn, *args, on_done=_ok, on_error=_err, **kwargs)
        app = QCoreApplication.instance()
        deadline = None if timeout_ms < 0 else time.monotonic() + timeout_ms / 1000.0
        while not done.is_set():
            if app is not None:
                app.processEvents()
            if done.wait(0.005):
                break
            if deadline is not None and time.monotonic() > deadline:
                raise TimeoutError(f"等待任务超时（{timeout_ms} ms）")
        if "error" in box:
            raise RuntimeError(str(box["error"]))
        return box.get("result")

    # ── 收尾 ─────────────────────────────────────────────────────
    def _retire(self, task: NovaTask) -> None:
        with self._lock:
            self._live.discard(task)
        # 坑 3：任务在线程池线程上跑完，释放该线程的连接，避免下一轮复用带脏状态。
        if self._db is not None:
            try:
                self._db.release_thread_connection()
            except Exception:  # noqa: BLE001 - 收尾失败不得影响任务结果
                log.warning("释放线程连接失败", exc_info=True)

    def shutdown(self, wait_ms: int = 3000) -> None:
        """取消所有在飞任务并等待线程退出（应用退出前调用）。"""
        self._closed = True
        with self._lock:
            tasks = list(self._live)
        for task in tasks:
            task.cancel()
        self._pool.waitForDone(wait_ms)
        with self._lock:
            self._live.clear()
        if self._db is not None:
            with contextlib.suppress(Exception):
                self._db.checkpoint()


def run_in_uow(database: NovaDatabase, fn: Callable[..., Any], *args: Any,
               write: bool = True, **kwargs: Any) -> Callable[..., Any]:
    """把一个"需要事务的函数"包成可直接 ``submit`` 的零参可调用。

    ::

        pool.submit(run_in_uow(db, repo.apply_delta, payload, actor="zhang"),
                    on_done=model.commitSucceeded)

    事务在**工作线程内**开启与提交，GUI 线程自始至终不持有 uow —— 这是
    "事务边界上移到仓储层"落地的最后一环。
    """

    def _job() -> Any:
        with database.unit_of_work(write=write) as uow:
            return fn(*args, uow=uow, **kwargs)

    _job.__name__ = getattr(fn, "__name__", "job")
    return _job


def _accepts_keyword(fn: Callable[..., Any], name: str) -> bool:
    try:
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):  # pragma: no cover - 内建可调用
        return False
    return name in params
