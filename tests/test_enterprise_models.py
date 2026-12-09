# tests/test_enterprise_models.py
# 旗舰栈 · 模型契约：Delta 语义 / 分页状态机 / 单行刷新 / 撤销 / 提交收敛。
"""模型层验收。

Delta 的三条硬语义（见 ``models/delta.py``）在界面上表现为什么：

* 把值改回原样 → 行不再是"已修改"（撤销标记自己消失）；
* 删掉一条还没保存的新增行 → 界面直接少一行，**不会**变成"待删除"；
* 删掉一条已有行 → 行还在、只是标成删除，且能撤销回来。
"""
from __future__ import annotations

import pytest

from pyside_orbit.models import (
    STATUS_CLEAN,
    STATUS_CREATED,
    STATUS_DELETED,
    STATUS_UPDATED,
    NovaDeltaSet,
    NovaRecordModel,
    NovaRecordRoles,
)


# ── DeltaSet ────────────────────────────────────────────────────
def test_mark_field_removes_entry_when_value_returns() -> None:
    delta = NovaDeltaSet()
    assert delta.mark_field("1", "done", 0, 1) is True
    assert delta.status_of("1") == STATUS_UPDATED
    assert delta.mark_field("1", "done", 1, 0) is False     # 改回原值
    assert delta.status_of("1") == STATUS_CLEAN
    assert delta.is_empty


def test_created_row_edits_do_not_count_as_updates() -> None:
    delta = NovaDeltaSet()
    delta.mark_created("tmp:1", {"title": "新"})
    assert delta.mark_field("tmp:1", "title", "新", "改了") is False
    assert delta.status_of("tmp:1") == STATUS_CREATED
    assert delta.counts == {"created": 1, "updated": 0, "deleted": 0}

def test_delete_unsaved_row_cancels_creation() -> None:
    """对数据库里不存在的行发 DELETE 是错的 —— 这里必须变成"撤销新增"。"""
    delta = NovaDeltaSet()
    delta.mark_created("tmp:1", {"title": "新"})
    assert delta.mark_deleted("tmp:1", {"title": "新"}) is False
    assert delta.status_of("tmp:1") == STATUS_CLEAN
    assert delta.counts == {"created": 0, "updated": 0, "deleted": 0}


def test_delete_existing_row_keeps_update_and_can_restore() -> None:
    delta = NovaDeltaSet()
    delta.mark_field("7", "done", 0, 1)
    assert delta.mark_deleted("7", {"id": 7, "done": 1}) is True
    assert delta.status_of("7") == STATUS_DELETED
    assert delta.mark_restored("7") is True
    assert delta.status_of("7") == STATUS_UPDATED     # 撤销删除回到"已修改"，不是"干净"


def test_payload_roundtrip_keeps_before_values() -> None:
    delta = NovaDeltaSet()
    delta.mark_created("tmp:1", {"title": "新"})
    delta.mark_field("3", "done", 0, 1)
    delta.mark_deleted("9", {"id": 9})
    payload = delta.to_payload()

    assert payload["created"] == [{"_key": "tmp:1", "title": "新"}]
    assert payload["updated"][0]["changes"] == {"done": 1}
    assert payload["updated"][0]["before"] == {"done": 0}
    assert payload["deleted"] == ["9"]

    restored = NovaDeltaSet.from_payload(payload)
    assert restored.counts == delta.counts
    assert restored.updated["3"]["done"] == (0, 1)     # 草稿恢复后仍可撤销
    assert restored.status_of("9") == STATUS_DELETED


# ── RecordModel ─────────────────────────────────────────────────
@pytest.fixture
def rows() -> list[dict]:
    return [{"id": i, "title": f"任务{i}", "done": 0} for i in range(1, 8)]


@pytest.fixture
def model(qt_app, rows) -> NovaRecordModel:
    m = NovaRecordModel(["title", "done"], key_field="id", page_size=3, parent=qt_app)
    m.setPageLoader(lambda offset, limit: (rows[offset:offset + limit], len(rows)))
    return m


def test_paging_state_machine(model: NovaRecordModel) -> None:
    assert model.canFetchMore() is True         # 总数未知时先取一次
    model.fetchMore()
    assert model.loaded == 3 and model.total == 7
    assert model.canFetchMore() is True
    while model.canFetchMore():
        model.fetchMore()
    assert model.loaded == 7
    assert model.canFetchMore() is False


def test_async_paging_emits_more_requested(qt_app) -> None:
    """没有同步 loader 时，模型必须把"该取哪一页"作为信号抛出去（桥接层异步接）。"""
    m = NovaRecordModel(["title"], page_size=2, parent=qt_app)
    requests: list[tuple[int, int]] = []
    m.moreRequested.connect(lambda off, lim: requests.append((off, lim)))
    m.fetchMore()
    assert requests == [(0, 2)]
    assert m.loading is True
    assert m.canFetchMore() is False          # 加载中挡住重入（防请求风暴）
    m.appendPage([{"id": 1, "title": "a"}, {"id": 2, "title": "b"}], 5)
    assert m.loading is False and m.canFetchMore() is True


def test_empty_page_sets_total_and_stops_looping(qt_app) -> None:
    m = NovaRecordModel(["title"], page_size=5, parent=qt_app)
    m.fetchMore()
    m.appendPage([], 0)
    assert m.total == 0 and m.canFetchMore() is False


def test_failed_load_unlocks_retry(qt_app) -> None:
    m = NovaRecordModel(["title"], page_size=5, parent=qt_app)
    errors: list[str] = []
    m.loadFailed.connect(errors.append)
    m.fetchMore()
    m.failLoad("数据库锁了")
    assert errors == ["数据库锁了"]
    assert m.canFetchMore() is True            # 失败后可以重试


def test_single_row_refresh_only_touches_one_row(model: NovaRecordModel) -> None:
    model.fetchMore()
    touched: list[tuple[int, int]] = []
    model.dataChanged.connect(lambda tl, br, _roles: touched.append((tl.row(), br.row())))
    assert model.setField(1, "done", 1) is True
    assert touched == [(1, 1)]                 # 只刷新第 1 行
    assert model.setField(1, "done", 1) is False   # 同值不刷
    assert touched == [(1, 1)]


def test_append_row_status_and_remove(model: NovaRecordModel) -> None:
    model.fetchMore()
    position = model.appendRow({"title": "新增"})
    assert position == 3
    assert model.statusOf(position) == STATUS_CREATED
    assert model.dirtyCount == 1
    assert model.removeRow(position) is True
    assert model.loaded == 3                   # 新增行被物理移除
    assert model.dirtyCount == 0               # 没留下"待删除"
    assert model.statusOf(3) == STATUS_CLEAN


def test_delete_and_restore_existing_row(model: NovaRecordModel) -> None:
    model.fetchMore()
    assert model.removeRow(0) is True
    assert model.loaded == 3                   # 行还在（可撤销）
    assert model.statusOf(0) == STATUS_DELETED
    assert model.statusLabel(0) == "删除"
    assert model.removeRow(0) is False         # 重复删除无效
    assert model.restoreRow(0) is True
    assert model.statusOf(0) == STATUS_CLEAN


def test_cancel_all_restores_in_memory(model: NovaRecordModel) -> None:
    model.fetchMore()
    model.setField(0, "title", "改了")
    model.setField(1, "done", 1)
    model.removeRow(2)
    model.appendRow({"title": "新增"})
    assert model.dirtyCount == 4

    model.cancelAll()
    assert model.dirtyCount == 0
    assert model.loaded == 3
    assert model.rowData(0)["title"] == "任务1"     # 修改被还原
    assert model.rowData(1)["done"] == 0
    assert model.statusOf(2) == STATUS_CLEAN         # 删除标记被清
    assert model.deltaPayload() == {"created": [], "updated": [], "deleted": []}


def test_commit_succeeded_rebinds_temp_key(model: NovaRecordModel) -> None:
    model.fetchMore()
    model.appendRow({"title": "新增"})
    temp_key = model.data(model.index(3), NovaRecordRoles.KeyRole)
    assert temp_key.startswith("tmp:")

    model.commitSucceeded({temp_key: 99})
    assert model.dirtyCount == 0
    assert model.rowForKey("99") == 3
    assert model.rowData(3)["id"] == 99


def test_apply_draft_replays_rows_and_status(model: NovaRecordModel) -> None:
    model.fetchMore()
    payload = {
        "created": [{"_key": "tmp:7", "title": "草稿新增", "done": 0}],
        "updated": [{"key": "2", "changes": {"done": 1}, "before": {"done": 0}}],
        "deleted": ["3"],
    }
    model.applyDraft(payload)
    assert model.rowData(model.rowForKey("2"))["done"] == 1
    assert model.rowForKey("tmp:7") >= 0
    assert model.statusOf(model.rowForKey("tmp:7")) == STATUS_CREATED
    assert model.statusOf(model.rowForKey("3")) == STATUS_DELETED
    assert model.dirtyCount == 3


def test_reload_clears_everything(model: NovaRecordModel) -> None:
    model.fetchMore()
    model.setField(0, "done", 1)
    model.reload()
    assert model.loaded == 0 and model.dirtyCount == 0
    assert model.canFetchMore() is True            # 回到"未知总数"


def test_columns_become_roles(model: NovaRecordModel) -> None:
    names = set(model.roleNames().values())
    assert b"title" in names and b"done" in names and b"id" in names
    assert b"editStatus" in names and b"rowKey" in names


def test_invalid_column_rejected(qt_app) -> None:
    with pytest.raises(ValueError):
        NovaRecordModel(["bad name"], parent=qt_app)
