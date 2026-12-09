# tests/test_enterprise_migrations.py
# 旗舰栈 · 迁移契约：版本推进 / 幂等 / 失败原子回滚 / 加列 / batch 重建 / 草稿存储。
"""迁移验收。

最要紧的一条：**失败必须整版回滚且不记账**。否则库会停在"表改了一半、版本号
没加"的状态，下一次启动重跑时撞上已存在的列，问题越滚越大。
"""
from __future__ import annotations

import pytest

from pyside_orbit.db import (
    NovaDatabase,
    NovaMigration,
    NovaMigrationError,
    NovaMigrator,
    NovaPendingStore,
    ensure_column,
    ensure_index,
    rebuild_table,
)

SCHEMA = "CREATE TABLE task(id INTEGER PRIMARY KEY, title TEXT NOT NULL)"


def _base() -> list[NovaMigration]:
    return [
        NovaMigration(1, "建任务表", statements=[SCHEMA]),
        NovaMigration(2, "加优先级", up=lambda uow: ensure_column(
            uow, "task", "prio", "INTEGER NOT NULL DEFAULT 0")),
        NovaMigration(3, "加状态索引", up=lambda uow: ensure_index(uow, "task", ["prio"])),
    ]


def test_upgrade_applies_in_order_and_is_idempotent() -> None:
    db = NovaDatabase.memory("mig")
    assert db.migrate(_base()) == [1, 2, 3]
    assert db.migrate(_base()) == []            # 幂等：已记账的不重跑
    assert db.schema_version() == 3
    history = NovaMigrator(db, _base()).history()
    assert [h["version"] for h in history] == [1, 2, 3]
    assert "prio" in db.columns_of("task")
    db.close()


def test_upgrade_to_target_stops_early() -> None:
    db = NovaDatabase.memory("mig-target")
    assert db.migrate(_base(), target=1) == [1]
    assert db.schema_version() == 1
    assert "prio" not in db.columns_of("task")
    assert db.migrate(_base()) == [2, 3]
    db.close()


def test_failed_migration_rolls_back_and_is_not_recorded() -> None:
    db = NovaDatabase.memory("mig-fail")
    db.migrate([NovaMigration(1, "建表", statements=[SCHEMA])])
    broken = [
        NovaMigration(1, "建表", statements=[SCHEMA]),
        NovaMigration(2, "坏语句", statements=[
            "ALTER TABLE task ADD COLUMN note TEXT",
            "ALTER TABLE task ADD COLUMN WHERE",       # 语法错
        ]),
    ]
    with pytest.raises(NovaMigrationError) as info:
        db.migrate(broken)
    assert "v2" in str(info.value)
    assert db.schema_version() == 1                  # 没记账
    assert "note" not in db.columns_of("task")       # 前一条也被回滚
    db.close()


def test_duplicate_versions_rejected_at_construction() -> None:
    db = NovaDatabase.memory("mig-dup")
    with pytest.raises(NovaMigrationError):
        NovaMigrator(db, [NovaMigration(1, "a"), NovaMigration(1, "b")])
    with pytest.raises(NovaMigrationError):
        NovaMigration(0, "zero")
    with pytest.raises(NovaMigrationError):
        NovaMigration(1, "  ")
    db.close()


def test_ensure_column_is_idempotent() -> None:
    db = NovaDatabase.memory("mig-col")
    db.migrate([NovaMigration(1, "建表", statements=[SCHEMA])])
    with db.unit_of_work() as uow:
        assert ensure_column(uow, "task", "extra", "TEXT") is True
    with db.unit_of_work() as uow:
        assert ensure_column(uow, "task", "extra", "TEXT") is False
    db.close()


def test_rebuild_table_keeps_data() -> None:
    db = NovaDatabase.memory("mig-rebuild")
    db.migrate([NovaMigration(1, "建表", statements=[SCHEMA])])
    db.execute("INSERT INTO task(title) VALUES ('a'), ('b')")

    def _rebuild(uow) -> None:
        ensure_column(uow, "task", "prio", "INTEGER NOT NULL DEFAULT 0")
        uow.execute("UPDATE task SET prio=1 WHERE title='b'")
        rebuild_table(
            uow, "task",
            'CREATE TABLE {table} (id INTEGER PRIMARY KEY, title TEXT NOT NULL, prio INTEGER)',
            ["id", "title", "prio"],
        )

    db.migrate([NovaMigration(1, "建表", statements=[SCHEMA]),
                NovaMigration(2, "改结构", up=_rebuild)])
    rows = db.query("SELECT title, prio FROM task ORDER BY id")
    assert rows == [{"title": "a", "prio": 0}, {"title": "b", "prio": 1}]
    assert db.columns_of("task") == ["id", "title", "prio"]
    db.close()


def test_plan_marks_applied_versions() -> None:
    db = NovaDatabase.memory("mig-plan")
    db.migrate(_base(), target=2)
    text = NovaMigrator(db, _base()).plan()
    assert "当前版本 v2" in text
    assert text.count("已应用") == 2 and "待应用" in text
    db.close()


def test_downgrade_requires_force_and_declared_down() -> None:
    db = NovaDatabase.memory("mig-down")
    migs = [
        NovaMigration(1, "建表", statements=[SCHEMA], down=["DROP TABLE task"]),
        NovaMigration(2, "无 down", up=lambda uow: ensure_column(uow, "task", "x", "TEXT")),
    ]
    db.migrate(migs)
    with pytest.raises(NovaMigrationError):
        NovaMigrator(db, migs).downgrade(0)                 # 没 force
    with pytest.raises(NovaMigrationError):
        NovaMigrator(db, migs).downgrade(0, force=True)      # v2 无 down
    db.close()


def test_downgrade_with_force_reverts() -> None:
    db = NovaDatabase.memory("mig-down2")
    migs = [NovaMigration(1, "建表", statements=[SCHEMA], down=["DROP TABLE task"])]
    db.migrate(migs)
    assert NovaMigrator(db, migs).downgrade(0, force=True) == [1]
    assert not db.table_exists("task")
    db.close()


# ── 草稿存储（本地优先） ────────────────────────────────────────
def test_pending_store_roundtrip() -> None:
    db = NovaDatabase.memory("pending")
    store = NovaPendingStore(db)
    assert store.count() == 0
    payload = {"created": [{"_key": "tmp:1", "title": "草稿"}],
               "updated": [{"key": "3", "changes": {"done": 1}, "before": {"done": 0}}],
               "deleted": ["9"]}
    store.save("taskboard", payload)
    draft = store.load("taskboard")
    assert draft is not None and draft.payload == payload
    assert draft.revision == 1 and not draft.is_empty
    assert store.scopes() == ["taskboard"]

    store.save("taskboard", {"created": [], "updated": [], "deleted": []}, revision=2)
    again = store.load("taskboard")
    assert again is not None and again.revision == 2 and again.is_empty

    assert store.drop("taskboard") is True
    assert store.load("taskboard") is None
    db.close()


def test_pending_store_tolerates_corrupt_payload() -> None:
    db = NovaDatabase.memory("pending-bad")
    store = NovaPendingStore(db)
    store.ensure()
    db.execute("INSERT INTO orbit_pending_changes(scope, payload, revision, updated_at)"
               " VALUES ('x', 'not-json', 1, 'now')")
    assert store.load("x") is None       # 草稿损坏不该让应用起不来
    db.close()
