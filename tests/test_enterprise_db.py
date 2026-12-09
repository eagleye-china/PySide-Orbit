# tests/test_enterprise_db.py
# 旗舰栈 · 数据层契约：配置解析 / 事务 / 嵌套 / 线程隔离 / 批量 / 异常映射。
"""数据层验收。

重点不是"能不能跑"，而是三条容易在自研数据层上翻车的性质：

* **回滚必须真回滚**（含嵌套 savepoint 只回滚内层）；
* **线程之间不能共享连接**（QThreadPool 复用的场景）；
* **异常必须映射成自家异常族**（上层不该 import sqlite3 才能 catch）。
"""
from __future__ import annotations

import sqlite3
import threading

import pytest

from pyside_orbit.db import (
    NovaDatabase,
    NovaDatabaseConfig,
    NovaDbConfigError,
    NovaDbError,
    NovaDbIntegrityError,
)


# ── 配置 ────────────────────────────────────────────────────────
def test_memory_config_uses_shared_cache_uri() -> None:
    cfg = NovaDatabaseConfig.memory("unit")
    assert cfg.is_sqlite and cfg.is_memory
    assert cfg.sqlite_target == "file:orbit-mem-unit?mode=memory&cache=shared"
    # 内存库不开 WAL（无意义），同步级别降为 OFF —— 这是显式取舍
    assert "journal_mode" not in cfg.effective_pragmas()
    assert cfg.effective_pragmas()["synchronous"] == "OFF"


def test_sqlite_url_parsing(tmp_path) -> None:
    assert NovaDatabaseConfig(url="sqlite:///rel.db").sqlite_target == "rel.db"
    assert NovaDatabaseConfig(url="sqlite:////abs/x.db").sqlite_target == "/abs/x.db"
    target = NovaDatabaseConfig.sqlite(tmp_path / "a.db").sqlite_target
    assert target.endswith("a.db") and tmp_path.as_posix() in target


def test_config_rejects_bad_driver() -> None:
    with pytest.raises(NovaDbConfigError):
        _ = NovaDatabaseConfig(url="sqlite:///a.db", driver="oracle").resolved_driver
    with pytest.raises(NovaDbConfigError):
        _ = NovaDatabaseConfig(url="postgresql://h/db", driver="sqlite").resolved_driver


def test_describe_masks_credentials() -> None:
    cfg = NovaDatabaseConfig(url="postgresql://user:secret@db.local:5432/app")
    assert "secret" not in cfg.describe()
    assert "db.local" in cfg.describe()


def test_from_env(monkeypatch) -> None:
    monkeypatch.setenv("ORBIT_TEST_URL", "sqlite:///env.db")
    assert NovaDatabaseConfig.from_env("ORBIT_TEST_URL").sqlite_target == "env.db"
    monkeypatch.delenv("ORBIT_TEST_URL")
    with pytest.raises(NovaDbConfigError):
        NovaDatabaseConfig.from_env("ORBIT_TEST_URL")


# ── 文件库与 PRAGMA ─────────────────────────────────────────────
def test_file_database_enables_wal(tmp_path) -> None:
    db = NovaDatabase.sqlite(tmp_path / "app.db")
    try:
        row = db.query_one("PRAGMA journal_mode")
        assert row and str(next(iter(row.values()))).lower() == "wal"
        assert db.scalar("PRAGMA foreign_keys") == 1
        assert db.scalar("PRAGMA synchronous") in (1, "1")     # NORMAL
    finally:
        db.close()


# ── 事务 ────────────────────────────────────────────────────────
def test_commit_and_rollback() -> None:
    db = NovaDatabase.memory("tx")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    with db.unit_of_work() as uow:
        uow.execute("INSERT INTO t(v) VALUES (?)", ("a",))
    assert db.scalar("SELECT COUNT(*) FROM t") == 1

    with pytest.raises(RuntimeError), db.unit_of_work() as uow:
        uow.execute("INSERT INTO t(v) VALUES (?)", ("b",))
        raise RuntimeError("业务失败")
    assert db.scalar("SELECT COUNT(*) FROM t") == 1
    db.close()


def test_auto_transaction_joins_outer_uow() -> None:
    """``db.execute`` 在已有事务里必须并入，而不是自己再开一个（否则批量提交失效）。"""
    db = NovaDatabase.memory("join")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    with pytest.raises(RuntimeError), db.unit_of_work():
        db.execute("INSERT INTO t(v) VALUES (?)", ("x",))
        raise RuntimeError("回滚")
    assert db.scalar("SELECT COUNT(*) FROM t") == 0
    db.close()


def test_savepoint_only_rolls_back_inner_block() -> None:
    db = NovaDatabase.memory("sp")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    with db.unit_of_work() as outer:
        outer.execute("INSERT INTO t(v) VALUES (?)", ("outer",))
        with pytest.raises(ValueError), outer.savepoint("inner") as inner:
            inner.execute("INSERT INTO t(v) VALUES (?)", ("inner",))
            raise ValueError("内层失败")
    rows = [r["v"] for r in db.query("SELECT v FROM t")]
    assert rows == ["outer"]
    db.close()


def test_commit_hooks_run_in_order_and_survive_errors() -> None:
    db = NovaDatabase.memory("hooks")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY)")
    seen: list[str] = []

    with db.unit_of_work() as uow:
        uow.after_commit(lambda: seen.append("first"))
        uow.after_commit(lambda: (_ for _ in ()).throw(RuntimeError("刷新失败")))
        uow.after_commit(lambda: seen.append("third"))
    # 一个刷新回调失败不得让整笔提交看起来失败，后续回调照跑
    assert seen == ["first", "third"]
    db.close()


def test_rollback_hooks_fire_on_failure() -> None:
    db = NovaDatabase.memory("rbh")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY)")
    seen: list[str] = []
    with pytest.raises(RuntimeError), db.unit_of_work() as uow:
        uow.after_rollback(lambda: seen.append("rb"))
        raise RuntimeError("boom")
    assert seen == ["rb"]
    db.close()


# ── 线程隔离 ────────────────────────────────────────────────────
def test_each_thread_gets_its_own_connection(tmp_path) -> None:
    """工作线程里的写入必须对主线程可见（共享同一文件库），且连接互不串台。"""
    db = NovaDatabase.sqlite(tmp_path / "thread.db")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    errors: list[BaseException] = []
    idents: list[int] = []

    def worker() -> None:
        try:
            with db.unit_of_work() as uow:
                uow.execute("INSERT INTO t(v) VALUES (?)", ("from-thread",))
            idents.append(threading.get_ident())
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            db.release_thread_connection()

    thread = threading.Thread(target=worker)
    thread.start()
    thread.join()
    assert not errors, errors
    assert db.scalar("SELECT COUNT(*) FROM t") == 1
    assert db.query_one("SELECT v FROM t")["v"] == "from-thread"
    db.close()


def test_batch_insert_executemany() -> None:
    db = NovaDatabase.memory("batch")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, v TEXT)")
    payload = [(f"v{i}",) for i in range(500)]
    assert db.executemany("INSERT INTO t(v) VALUES (?)", payload) == 500
    assert db.scalar("SELECT COUNT(*) FROM t") == 500
    db.close()


# ── 异常族映射 ──────────────────────────────────────────────────
def test_integrity_error_is_mapped() -> None:
    db = NovaDatabase.memory("integrity")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, code TEXT UNIQUE)")
    db.execute("INSERT INTO t(code) VALUES ('A')")
    with pytest.raises(NovaDbIntegrityError):
        db.execute("INSERT INTO t(code) VALUES ('A')")
    db.close()


def test_operational_error_is_mapped() -> None:
    db = NovaDatabase.memory("operr")
    with pytest.raises(NovaDbError):
        db.query("SELECT * FROM not_a_table")
    db.close()


def test_closed_database_refuses_work() -> None:
    db = NovaDatabase.memory("closed")
    db.close()
    with pytest.raises(NovaDbError):
        _ = db.driver


def test_context_manager_closes(tmp_path) -> None:
    with NovaDatabase.sqlite(tmp_path / "ctx.db") as db:
        db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY)")
    with pytest.raises(NovaDbError):
        _ = db.driver


def test_checkpoint_is_noop_for_memory() -> None:
    db = NovaDatabase.memory("ckpt")
    db.checkpoint()          # 不抛即可（内存库无 WAL）
    db.close()


def test_stats_and_table_introspection(tmp_path) -> None:
    db = NovaDatabase.sqlite(tmp_path / "stats.db")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, a TEXT)")
    stats = db.stats()
    assert stats["dialect"] == "sqlite" and stats["closed"] is False
    assert db.table_exists("t") and not db.table_exists("nope")
    assert db.columns_of("t") == ["id", "a"]
    db.close()


@pytest.mark.parametrize("bad", ["t; DROP TABLE t", "1abc", "", "a-b", "__x"])
def test_quote_ident_rejects(bad: str) -> None:
    from pyside_orbit.db import quote_ident

    with pytest.raises(NovaDbError):
        quote_ident(bad)


def test_sqlite3_not_leaked_to_upper_layers() -> None:
    """契约：``sqlite3.IntegrityError`` 只应被驱动层消化，不该冒到调用方。

    这里用真实违反约束来证明「上层只看到 NovaDbIntegrityError」。
    """
    db = NovaDatabase.memory("leak")
    db.execute("CREATE TABLE t(id INTEGER PRIMARY KEY, code TEXT UNIQUE)")
    db.execute("INSERT INTO t(code) VALUES ('A')")
    try:
        db.execute("INSERT INTO t(code) VALUES ('A')")
    except NovaDbIntegrityError:
        pass
    except sqlite3.Error as exc:  # pragma: no cover - 出现即违规
        raise AssertionError(f"sqlite3 异常泄漏到上层：{exc}") from exc
    db.close()
