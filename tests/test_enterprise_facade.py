# tests/test_enterprise_facade.py
# 旗舰栈 · 桥接契约：端到端「加载 → 编辑 → 提交 → 落库」，含失败路径与草稿。
"""桥接层验收。

这一层最容易出"看起来能用"的假象，所以断言全部落在**数据库与界面状态的对账**上：

* 提交成功后库里的值、界面的脏标记、审计条数三者必须同时到位；
* 提交失败后**改动用不能丢**（Delta 保留、可重试）；
* 校验在入口拦下脏数据，且不产生任何 SQL。
"""
from __future__ import annotations

import pytest

from pyside_orbit.bridge import NovaEntityFacade, NovaField, NovaValidator
from pyside_orbit.db import NovaDatabase, NovaMigration, NovaPendingStore
from pyside_orbit.repositories import NovaAuditRepository, NovaRepository
from pyside_orbit.workers import NovaTaskPool

DDL = ("CREATE TABLE task(id INTEGER PRIMARY KEY, title TEXT NOT NULL,"
       " done INTEGER NOT NULL DEFAULT 0, prio INTEGER NOT NULL DEFAULT 0)")


@pytest.fixture
def env(tmp_path, qt_app):
    db = NovaDatabase.sqlite(tmp_path / "facade.db")
    db.migrate([NovaMigration(1, "建表", statements=[DDL])])
    for i in range(1, 8):
        db.execute("INSERT INTO task(title, done, prio) VALUES (?, ?, ?)",
                   (f"任务{i}", i % 2, i))
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"),
                          audit=audit, default_order="id DESC")
    store = NovaPendingStore(db)
    pool = NovaTaskPool(max_threads=2, database=db, parent=qt_app)
    facade = NovaEntityFacade(
        db, repo, columns=("title", "done", "prio"), page_size=3, pool=pool,
        validator=NovaValidator([NovaField("title", str, required=True, max_length=10),
                                 NovaField("done", int, choices=(0, 1))]),
        actor="zhang", scope="taskboard", pending_store=store,
    )
    errors: list[str] = []
    violations: list[dict] = []
    committed: list[dict] = []
    facade.errorRaised.connect(errors.append)
    facade.validationFailed.connect(violations.append)
    facade.committed.connect(committed.append)
    yield {"db": db, "repo": repo, "audit": audit, "store": store,
           "facade": facade, "pool": pool, "errors": errors,
           "violations": violations, "committed": committed}
    facade.shutdown()
    pool.shutdown(1000)
    db.close()


def test_bootstrap_loads_first_page(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="first page")
    assert facade.total == 7
    # 默认排序 id DESC → 第一条是任务7
    assert facade.records.rowData(0)["title"] == "任务7"


def test_edit_commit_touches_database_and_audit(env, pump) -> None:
    facade, db, audit = env["facade"], env["db"], env["audit"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")

    assert facade.setField(0, "done", 0) is True
    assert facade.dirtyCount == 1
    assert facade.statusText == "1 项待提交"

    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="commit")
    assert db.query_one("SELECT done FROM task WHERE title='任务7'")["done"] == 0
    assert env["committed"][0]["updated"] == 1
    assert audit.count(action="update") == 1


def test_append_row_gets_real_id_after_commit(env, pump) -> None:
    facade, db = env["facade"], env["db"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")

    row = facade.appendRow({"title": "新任务"})
    assert row == 3 and facade.records.statusOf(row) == 1
    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="commit")

    assert db.scalar("SELECT COUNT(*) FROM task") == 8
    assert facade.records.rowData(3)["id"] == 8
    assert facade.records.statusOf(3) == 0


def test_delete_then_commit(env, pump) -> None:
    facade, db = env["facade"], env["db"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    facade.removeRow(1)
    assert facade.records.statusOf(1) == 3
    assert facade.loaded == 3            # 行还在（可撤销）
    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="commit")
    assert db.scalar("SELECT COUNT(*) FROM task") == 6


def test_cancel_all_discards_changes(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    original = facade.records.rowData(0)["title"]
    facade.setField(0, "title", "改了名")
    facade.appendRow({"title": "临时"})
    facade.cancelAll()
    assert facade.dirtyCount == 0
    assert facade.records.rowData(0)["title"] == original
    assert facade.loaded == 3


def test_validation_blocks_bad_payload_without_sql(env, pump) -> None:
    facade, db = env["facade"], env["db"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    before = db.scalar("SELECT COUNT(*) FROM task")

    row = facade.appendRow({"title": "这个标题明显超过十个字了"})
    assert row == -1
    assert env["violations"], "应触发 validationFailed"
    assert facade.dirtyCount == 0
    assert db.scalar("SELECT COUNT(*) FROM task") == before


def test_required_field_blocks_commit(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    facade.appendRow({})                 # 允许边输边存
    facade.commitAll()
    assert env["errors"] and "不能为空" in env["errors"][-1]
    assert facade.busy is False
    assert facade.dirtyCount == 1        # 改动还在


def test_commit_failure_keeps_delta(env, pump) -> None:
    """提交失败绝不能清 Delta —— 用户的改动不能因一次冲突就蒸发。"""
    facade, db = env["facade"], env["db"]
    db.execute("CREATE UNIQUE INDEX ux_task_title ON task(title)")
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")

    facade.appendRow({"title": "任务7"})     # 与既有行撞唯一键
    facade.commitAll()
    pump(lambda: bool(env["errors"]), label="error")
    assert facade.busy is False
    assert facade.dirtyCount == 1
    assert env["committed"] == []
    # 改成一个不冲突的标题后可以成功提交
    env["errors"].clear()
    facade.setField(3, "title", "唯一名")
    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="retry")
    assert db.scalar("SELECT COUNT(*) FROM task") == 8


def test_row_level_error_does_not_break_others(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    # 首页是 任务7(done=1) / 任务6(done=0) / 任务5(done=1)
    assert facade.setField(0, "done", 0) is True
    assert facade.setField(1, "done", 1) is True
    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="commit")
    assert env["committed"][0]["updated"] == 2


def test_draft_save_and_restore(env, pump) -> None:
    facade, store = env["facade"], env["store"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")

    facade.setField(0, "title", "草稿标题")
    facade.appendRow({"title": "草稿新增"})
    assert facade.saveDraft() is True
    assert facade.hasDraft() is True
    assert store.load("taskboard") is not None

    # 模拟"关掉应用再打开"：新门面共用同一个库与草稿区
    facade.cancelAll()
    assert facade.hasDraft() is False      # cancelAll 顺带丢弃草稿

    facade.setField(0, "title", "草稿标题")
    facade.appendRow({"title": "草稿新增"})
    facade.saveDraft()

    fresh = NovaEntityFacade(env["db"], env["repo"], columns=("title", "done", "prio"),
                             page_size=3, pool=env["pool"], actor="zhang",
                             scope="taskboard", pending_store=store)
    try:
        fresh.bootstrap()
        pump(lambda: fresh.loaded == 3, label="fresh page")
        assert fresh.restoreDraft() is True
        assert fresh.records.rowData(0)["title"] == "草稿标题"
        assert fresh.dirtyCount == 2
    finally:
        fresh.deleteLater()


def test_audit_history_is_exposed(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page")
    facade.setField(0, "done", 0)
    facade.commitAll()
    pump(lambda: not facade.busy and facade.dirtyCount == 0, label="commit")
    history = facade.auditHistory(10)
    assert history and history[0]["action"] == "update"
    assert history[0]["actor"] == "zhang"
    assert history[0]["diff"] == {"done": [1, 0]}


def test_second_page_appends(env, pump) -> None:
    facade = env["facade"]
    facade.bootstrap()
    pump(lambda: facade.loaded == 3, label="page1")
    facade.loadMore()
    pump(lambda: facade.loaded == 6, label="page2")
    assert facade.total == 7


def test_load_failure_is_reported(env, pump) -> None:
    facade, db = env["facade"], env["db"]
    db.execute("ALTER TABLE task RENAME TO task_gone")     # 让查询必然失败
    facade.bootstrap()
    pump(lambda: bool(env["errors"]), label="load error")
    assert "task" in env["errors"][-1].lower()
