# tests/test_enterprise_workers.py
# 旗舰栈 · 异步层契约：异常回传 / 取消 / 引用自持 / 队列上限 / 事务注入。
"""异步层验收。

三条判据对应三个真实故障：

* **工作线程的异常必须能被 GUI 收到**（``sys.excepthook`` 抓不到 Qt 线程）；
* **QRunnable 的 Python 对象不能提前被 GC**（否则崩在 C++ 层，报 ``0xc0000374``）；
* **任务收尾要释放线程连接**（线程池复用，不释放就会把脏事务带给下一个任务）。
"""
from __future__ import annotations

import threading
import time

import pytest

from pyside_orbit.db import NovaDatabase
from pyside_orbit.workers import (
    NovaTaskError,
    NovaTaskPool,
    NovaTaskRejectedError,
    run_in_uow,
)


@pytest.fixture
def pool(qt_app):
    p = NovaTaskPool(max_threads=2, parent=qt_app)
    yield p
    p.shutdown(1000)


def test_finished_carries_result(pool, pump) -> None:
    got: list[object] = []
    pool.submit(lambda a, b: a + b, 2, 3, on_done=got.append)
    pump(lambda: bool(got), label="finished")
    assert got == [5]


def test_failure_is_captured_not_swallowed(pool, pump) -> None:
    errors: list[NovaTaskError] = []
    pool.submit(lambda: 1 / 0, on_error=errors.append)
    pump(lambda: bool(errors), label="failed")
    assert errors[0].type == "ZeroDivisionError"
    assert "division by zero" in errors[0].message
    assert "ZeroDivisionError" in errors[0].traceback      # 堆栈要留全
    assert errors[0].brief() == "division by zero"


def test_task_handle_is_injected(pool, pump) -> None:
    """``fn`` 声明 ``task`` 形参时自动注入，可用于协作式取消与进度。"""
    seen: list[str] = []
    progress: list[int] = []

    def job(task) -> str:
        task.report(50, "半程")
        seen.append(task.name)
        return "done"

    pool.submit(job, name="report-job", on_progress=lambda p, _m: progress.append(p))
    pump(lambda: bool(seen) and bool(progress), label="progress")
    assert seen == ["report-job"]
    assert progress == [50]


def test_cancel_before_start(pool, pump) -> None:
    gate = threading.Event()
    errors: list[NovaTaskError] = []
    started: list[int] = []

    blockers = [pool.submit(lambda: gate.wait(2), on_done=lambda _r: started.append(1))
                for _ in range(2)]                      # 占满两个线程
    victim = pool.submit(lambda: started.append(2), on_error=errors.append)
    victim.cancel()
    gate.set()
    pump(lambda: bool(errors), label="cancelled")
    assert errors[0].type == "Cancelled"
    for b in blockers:
        b.cancel()


def test_queue_limit_rejects(pool) -> None:
    tight = NovaTaskPool(max_threads=1, queue_limit=1)
    gate = threading.Event()
    try:
        tight.submit(lambda: gate.wait(1))
        with pytest.raises(NovaTaskRejectedError):
            tight.submit(lambda: None)
    finally:
        gate.set()
        tight.shutdown(1000)


def test_closed_pool_rejects(qt_app) -> None:
    p = NovaTaskPool(max_threads=1, parent=qt_app)
    p.shutdown(500)
    with pytest.raises(NovaTaskRejectedError):
        p.submit(lambda: None)


def test_run_in_uow_opens_transaction_inside_worker(tmp_path, qt_app, pump) -> None:
    db = NovaDatabase.sqlite(tmp_path / "worker.db")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    pool = NovaTaskPool(max_threads=1, database=db, parent=qt_app)
    results: list[str] = []

    def job(uow) -> str:
        uow.execute("INSERT INTO t(v) VALUES (?)", ("线程内写入",))
        assert uow.database.driver.in_transaction is True
        return "ok"

    pool.submit(run_in_uow(db, job), on_done=results.append)
    pump(lambda: bool(results), label="uow job")
    assert results == ["ok"]
    assert db.scalar("SELECT COUNT(*) FROM t") == 1
    pool.shutdown(1000)
    db.close()


def test_worker_connection_released_after_task(tmp_path, qt_app, pump) -> None:
    """任务收尾必须释放该线程的连接：不然池里下一个任务会继承脏事务。"""
    db = NovaDatabase.sqlite(tmp_path / "release.db")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    pool = NovaTaskPool(max_threads=1, database=db, parent=qt_app)
    done: list[int] = []

    def leaky(uow) -> None:
        uow.execute("INSERT INTO t(v) VALUES ('x')")
        # 故意不在任务里关闭 —— 清除责任在池的 _retire

    pool.submit(run_in_uow(db, leaky), on_done=lambda _r: done.append(1))
    pump(lambda: bool(done), label="leaky")
    pump(lambda: pool.active == 0, label="retire")
    # 若连接没释放，这条主线程写入可能撞上"database is locked"
    db.execute("INSERT INTO t(v) VALUES ('main')")
    assert db.scalar("SELECT COUNT(*) FROM t") == 2
    pool.shutdown(1000)
    db.close()


def test_submit_blocking(pool) -> None:
    assert pool.submit_blocking(lambda: "sync") == "sync"
    with pytest.raises(RuntimeError):
        pool.submit_blocking(lambda: (_ for _ in ()).throw(ValueError("坏")))


def test_active_count_tracks_live_tasks(pool, pump) -> None:
    gate = threading.Event()
    pool.submit(lambda: gate.wait(1))
    assert pool.active >= 1
    gate.set()
    pump(lambda: pool.active == 0, label="drain")


def test_max_threads_default_is_at_least_two(qt_app) -> None:
    p = NovaTaskPool(parent=qt_app)
    try:
        assert p.max_threads >= 2
    finally:
        p.shutdown(500)


def test_shutdown_is_idempotent(qt_app) -> None:
    p = NovaTaskPool(max_threads=1, parent=qt_app)
    p.shutdown(500)
    p.shutdown(500)      # 不抛
    time.sleep(0.01)
