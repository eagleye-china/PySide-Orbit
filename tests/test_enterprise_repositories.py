# tests/test_enterprise_repositories.py
# 旗舰栈 · 仓储契约：CRUD / 分页 / 字段级批量提交 / 审计 / 注入防护。
"""仓储验收。

三条被反复验证过的性质：

* **分页的 count 与 select 用同一 where** —— 否则"共 100 条但翻到第 3 页就空"。
* **批量提交是字段级 diff** —— 改一列只发一列，同列集合并成一次 executemany。
* **标识符白名单** —— 表名/列名/排序片段出现任何非标识符字符立刻报错。
"""
from __future__ import annotations

import pytest

from pyside_orbit.db import NovaDatabase, NovaDbError
from pyside_orbit.repositories import NovaAuditRepository, NovaRepository

DDL = ("CREATE TABLE task(id INTEGER PRIMARY KEY, title TEXT NOT NULL,"
       " done INTEGER NOT NULL DEFAULT 0, prio INTEGER NOT NULL DEFAULT 0)")


@pytest.fixture
def db():
    database = NovaDatabase.memory("repo-unit")
    database.execute(DDL)
    yield database
    database.close()


@pytest.fixture
def repo(db):
    return NovaRepository(db, "task", columns=("title", "done", "prio"),
                          default_order="id DESC")


def _seed(repo: NovaRepository, n: int = 5) -> list[int]:
    return [repo.insert({"title": f"任务{i}", "done": i % 2, "prio": i})
            for i in range(1, n + 1)]


# ── CRUD ────────────────────────────────────────────────────────
def test_insert_get_update_delete(repo: NovaRepository) -> None:
    key = repo.insert({"title": "写方案", "done": 0, "prio": 3})
    row = repo.get(key)
    assert row is not None and row["title"] == "写方案"
    assert repo.exists(key) is True

    assert repo.update(key, {"done": 1}) == 1
    assert repo.get(key)["done"] == 1
    assert repo.update(key, {}) == 0            # 空改动不产生 SQL

    assert repo.delete(key) == 1
    assert repo.get(key) is None
    assert repo.exists(key) is False


def test_insert_many_requires_uniform_keys(repo: NovaRepository) -> None:
    assert repo.insert_many([{"title": "a"}, {"title": "b"}]) == 2
    with pytest.raises(NovaDbError):
        repo.insert_many([{"title": "a"}, {"prio": 1}])


def test_paging_uses_same_where_for_count(repo: NovaRepository) -> None:
    _seed(repo, 7)
    page = repo.page(0, 3, where="done=?", params=(1,), order="id ASC")
    assert page.total == 4 and len(page.rows) == 3 and page.has_more is True
    last = repo.page(3, 3, where="done=?", params=(1,), order="id ASC")
    assert last.total == 4 and len(last.rows) == 1 and last.has_more is False


def test_delete_many_chunks_over_sqlite_variable_limit(repo: NovaRepository) -> None:
    keys = [repo.insert({"title": f"t{i}"}) for i in range(600)]
    assert repo.delete_many(keys) == 600
    assert repo.count() == 0


def test_pluck_and_clear(repo: NovaRepository) -> None:
    _seed(repo, 3)
    assert repo.pluck("title") == ["任务3", "任务2", "任务1"]   # 默认排序 id DESC
    assert repo.clear("done=?", (1,)) == 2                     # 任务1、任务3 的 done=1
    assert repo.count() == 1


# ── 批量提交 ────────────────────────────────────────────────────
def test_apply_delta_three_way(db: NovaDatabase, repo: NovaRepository) -> None:
    keys = _seed(repo, 3)
    payload = {
        "created": [{"_key": "tmp:1", "title": "新任务", "done": 0, "prio": 9}],
        "updated": [{"key": keys[0], "changes": {"done": 1}},
                    {"key": keys[1], "changes": {"done": 1}}],
        "deleted": [keys[2]],
    }
    result = repo.apply_delta(payload, actor="zhang")
    assert (result.inserted, result.updated, result.deleted) == (1, 2, 1)
    assert result.total == 4
    assert result.created_keys["tmp:1"] == 4
    assert repo.count() == 3
    assert repo.get(keys[0])["done"] == 1
    assert repo.get(keys[2]) is None


def test_apply_delta_is_atomic(db: NovaDatabase, repo: NovaRepository) -> None:
    """一笔 Delta 里既有成功语句又有失败语句时，整笔回滚（不留半条）。"""
    _seed(repo, 2)
    with pytest.raises(NovaDbError):
        # 第一行合法、第二行违反 NOT NULL → 第一行也必须消失
        repo.apply_delta({"created": [{"_key": "tmp:1", "title": "ok"},
                                      {"_key": "tmp:2", "title": None}],
                          "updated": [], "deleted": []}, actor="x")
    assert repo.count() == 2            # 只有 seed 的两条，没有 "ok"


def test_apply_delta_groups_same_column_set(db: NovaDatabase) -> None:
    """同一列集的多行改动应合并成一次 executemany（Array DML 落点）。"""
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"), audit=audit)
    keys = [repo.insert({"title": f"t{i}", "done": 0}) for i in range(4)]
    repo.apply_delta({"created": [],
                      "updated": [{"key": k, "changes": {"done": 1}} for k in keys],
                      "deleted": []}, actor="batch")
    assert repo.count("done=?", (1,)) == 4
    assert audit.count(action="update", table="task") == 4


def test_unchanged_value_produces_no_audit(db: NovaDatabase) -> None:
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"), audit=audit)
    key = repo.insert({"title": "x", "done": 1})
    before = audit.count()
    repo.apply_delta({"created": [], "updated": [{"key": key, "changes": {"done": 1}}],
                      "deleted": []}, actor="noop")
    assert audit.count() == before        # 同值不发噪音审计


def test_apply_delta_accepts_caller_uow(db: NovaDatabase, repo: NovaRepository) -> None:
    """给了 uow 就必须并入调用方事务：调用方回滚，Delta 也不该落库。"""
    with pytest.raises(RuntimeError), db.unit_of_work() as uow:
        repo.apply_delta({"created": [{"_key": "t", "title": "x"}],
                          "updated": [], "deleted": []}, uow=uow)
        raise RuntimeError("外层反悔")
    assert repo.count() == 0


# ── 审计 ────────────────────────────────────────────────────────
def test_audit_records_only_changed_fields(db: NovaDatabase) -> None:
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"), audit=audit)
    key = repo.insert({"title": "写方案", "done": 0, "prio": 5})
    repo.apply_delta({"created": [], "updated": [{"key": key, "changes": {"done": 1}}],
                      "deleted": []}, actor="zhang")
    entry = audit.for_record("task", key)[0]
    assert entry.action == "update" and entry.actor == "zhang"
    assert entry.before == {"done": 0}     # 只取将被改的列，不取整行
    assert entry.after == {"done": 1}
    assert entry.diff() == {"done": (0, 1)}


def test_audit_delete_keeps_before_snapshot(db: NovaDatabase) -> None:
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"), audit=audit)
    key = repo.insert({"title": "将被删", "done": 0})
    repo.apply_delta({"created": [], "updated": [], "deleted": [key]}, actor="zhang")
    entry = audit.for_record("task", key)[0]
    assert entry.action == "delete"
    assert entry.before is not None and entry.before["title"] == "将被删"


def test_audit_is_append_only(db: NovaDatabase) -> None:
    """台账没有"改"和"删"的入口 —— 能被应用删掉的审计等于没有审计。"""
    audit = NovaAuditRepository(db).ensure()
    for forbidden in ("update", "delete", "clear", "truncate"):
        assert not hasattr(audit, forbidden), forbidden
    assert hasattr(audit, "log") and hasattr(audit, "tail")


def test_audit_tail_and_filters(db: NovaDatabase) -> None:
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "task", columns=("title", "done", "prio"), audit=audit)
    keys = [repo.insert({"title": f"t{i}", "done": 0}) for i in range(3)]
    assert audit.count(action="insert", table="task") == 3
    repo.apply_delta({"created": [], "updated": [{"key": k, "changes": {"done": 1}}
                                                 for k in keys], "deleted": []}, actor="a")
    assert audit.count(action="update") == 3
    assert len(audit.tail(2)) == 2
    assert len(audit.tail(10, actor="a")) == 3
    assert len(audit.tail(10, table="other")) == 0


# ── 注入防护 ────────────────────────────────────────────────────
@pytest.mark.parametrize("table", ["task; DROP TABLE task", "task--", "1task", ""])
def test_bad_table_name_rejected(db: NovaDatabase, table: str) -> None:
    with pytest.raises(NovaDbError):
        NovaRepository(db, table)


def test_bad_order_rejected(repo: NovaRepository) -> None:
    _seed(repo, 2)
    with pytest.raises(NovaDbError):
        repo.select(order="id; DROP TABLE task")
    assert repo.select(order="id desc")[0]["id"] == 2      # 合法写法照常
    assert repo.select(order="id ASC")[0]["id"] == 1


def test_column_whitelist_enforced(repo: NovaRepository) -> None:
    with pytest.raises(NovaDbError):
        repo.update(1, {"secret": "x"})


def test_where_injection_rejected(repo: NovaRepository) -> None:
    with pytest.raises(NovaDbError):
        repo.select(where="1=1; DROP TABLE task")
    with pytest.raises(NovaDbError):
        repo.count(where="1=1 -- ")


def test_values_are_parameterised(db: NovaDatabase, repo: NovaRepository) -> None:
    evil = "'; DROP TABLE task; --"
    key = repo.insert({"title": evil})
    assert repo.get(key)["title"] == evil
    assert repo.count() == 1
