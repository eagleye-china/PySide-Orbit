# tests/test_datagrid_data_layer.py
# T58（2026-12-09）：NovaDataGrid 数据层在 pyside-orbit 的验收（随组件自 nova 迁入）
"""NovaDataGrid 数据层 + 迁移契约。

数据层：列定义 / role 转发 / 批量增量 / 列显隐 / 过滤 / 分页切片 / 展开代理。
契约层：qmldir 导出 15、冻结面 15 且属性不再是空表（T58 修正 PROP_RE 后的硬约束）、
        demo 走 init_orbit + `Orbit.NovaDataGrid`、nova 侧 shim 指向本库。
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
QML_DIR = ROOT / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit"
API_DIR = ROOT / "api"


@pytest.fixture(scope="module")
def pipeline():
    from PySide6.QtCore import Qt

    from pyside_orbit.datagrid import (
        SEVERITY_FIELD,
        NovaDataGridColumn,
        NovaDataGridFilterProxy,
        NovaDataGridModel,
        NovaDataGridPagedProxy,
        NovaDataGridPagination,
        NovaDataGridRoles,
    )

    cols = [
        NovaDataGridColumn("slot", "槽号", width=100),
        NovaDataGridColumn("v", "电压(V)", width=110, editable=True, editor="number"),
        NovaDataGridColumn("state", "状态", width=90, visible=False),
    ]
    rows = [
        {"slot": "A01", "v": 4.12, "state": "ok", SEVERITY_FIELD: 0},
        {"slot": "B02", "v": 3.98, "state": "warn", SEVERITY_FIELD: 1},
    ]
    table = NovaDataGridModel(cols, rows, row_key="slot")
    pagination = NovaDataGridPagination(page_size=1)
    fp = NovaDataGridFilterProxy()
    fp.setSourceModel(table)
    pp = NovaDataGridPagedProxy(pagination)
    pp.setSourceModel(fp)
    pagination.setTotal(2)
    return table, fp, pp, pagination, Qt, NovaDataGridRoles


def test_model_surface(pipeline):
    table, _fp, _pp, _p, Qt, roles = pipeline
    assert table.rowCount() == 2 and table.columnCount() == 2
    assert table.headerData(0, Qt.Orientation.Horizontal) == "槽号"
    assert table.data(table.index(0, 1), roles.DisplayRole) == 4.12
    assert table.data(table.index(1, 1), roles.SeverityRole) == 1
    assert table.flags(table.index(0, 1)) & Qt.ItemFlag.ItemIsEditable
    assert table.roleNames()[roles.HighlightedRole] == b"highlighted"


def test_edit_and_batch(pipeline):
    table, _fp, _pp, _p, _Qt, _roles = pipeline
    assert table.setRawValue(0, 1, "4.30") is True
    assert table.getRawValue(0, 1) == 4.30
    assert table.setRawValue(0, 1, "not-a-number") is False
    table.batchUpdate([{"slot": "B02", "v": 4.01}])
    assert table.getRawValue(1, 1) == 4.01
    assert table.allRows()[1]["slot"] == "B02"


def test_column_visibility_and_roles(pipeline):
    table, fp, _pp, _p, _Qt, _roles = pipeline
    table.setVisibleColumns(["slot", "v", "state"])
    assert table.columnCount() == 3
    assert fp.roleNames() == table.roleNames()
    table.setVisibleColumns(["slot", "v"])


def test_filter_and_paging(pipeline):
    _table, fp, pp, pagination, _Qt, _roles = pipeline
    fp.setQuickFilter("A01")
    assert fp.rowCount() == 1 and fp.filterActive is True
    fp.clearFilters()
    assert fp.filterActive is False
    assert pagination.pageCount == 2
    assert pagination.startIndex == 0 and pagination.endIndex == 1
    assert pp.rowCount() == 1
    pagination.nextPage()
    assert pagination.currentPage == 2 and pagination.startIndex == 1
    assert pp.rowCount() == 1
    pagination.firstPage()


def test_expand_proxy_mapping(pipeline):
    from pyside_orbit.datagrid import NovaDataGridExpandProxy

    table, _fp, _pp, _p, _Qt, roles = pipeline
    proxy = NovaDataGridExpandProxy()
    proxy.setSourceModel(table)
    assert proxy.roleNames()[roles.IsExpansionRole] == b"isExpansion"
    proxy.toggleRow(0)
    assert proxy.rowCount() == 3 and proxy.expanded == ["A01"]
    assert proxy.mapToSource(proxy.index(1, 0)).row() == 0
    proxy.toggleRow(1)
    assert proxy.rowCount() == 2 and proxy.expanded == []


# ── 迁移契约 ──────────────────────────────────────────────────
def test_qmldir_exports_all() -> None:
    lines = [ln.strip() for ln in (QML_DIR / "qmldir").read_text(encoding="utf-8").splitlines()]
    exports = [ln for ln in lines if len(ln.split()) >= 3 and ln.split()[1].startswith("1.")]
    assert len(exports) == 15          # 13 组合壳 + NovaDataGrid + NovaSegmented（0.3.0）
    assert "NovaDataGrid 1.0 Controls/NovaDataGrid.qml" in lines      # T60 物理归 Controls/
    assert "NovaSegmented 1.0 Controls/NovaSegmented.qml" in lines    # 0.3.0「三象」
    assert sum(1 for ln in lines if " 1.0 LayoutShell/" in ln) == 13


def test_freeze_has_props() -> None:
    """T58 修正 gen_api_freeze.PROP_RE 后，提升壳的属性必须真的进清单（不再 0 属性）。

    T67 重冻后 DataGrid 由 80/17/23 降为 **61/17/15**：少掉的 19 项 props 与 8 个
    ``onXxxChanged()`` 全是 ``delegate`` 作用域里的声明（含 ``ro colDef:var`` 重复
    4 次），被行级正则当成了组件公开面。删除是修正，不是回退。
    """
    apis = sorted(API_DIR.glob("orbit-api-*.json"),
                  key=lambda p: tuple(int(x) for x in p.stem.split("-")[-1].split(".")))
    man = json.loads(apis[-1].read_text(encoding="utf-8"))
    assert man["counts"]["total"] == 15
    grid = man["types"]["Nova.Orbit.NovaDataGrid"]
    assert (len(grid["props"]), len(grid["signals"]), len(grid["methods"])) == (61, 17, 15)
    assert grid["a11y"] == "interactive"
    for name, entry in man["types"].items():
        if name.endswith("NovaDataGrid"):
            continue
        assert entry["props"], f"{name} 属性仍为空 —— 解析口径未生效"


def test_nova_shim_retired_in_1190() -> None:
    """T69 / nova 1.19.0：转发 shim `pyside_nova.datagrid` 已随转发壳整体退场。

    本库是 NovaDataGrid 数据层的唯一物理实现；nova 侧同名包不再存在，旧代码须
    直接 ``from pyside_orbit.datagrid import ...``。
    """
    shim_dir = ROOT.parent / "pyside-nova" / "src" / "pyside_nova" / "datagrid"
    assert not shim_dir.exists(), "nova 1.19.0 起 datagrid 转发包应已删除"
    assert (ROOT / "src" / "pyside_orbit" / "datagrid" / "model.py").is_file()


def test_demo_wiring() -> None:
    demo = ROOT / "examples" / "controls" / "datagrid_demo"
    runner = (demo / "run.py").read_text(encoding="utf-8")
    view = (demo / "main.qml").read_text(encoding="utf-8")
    assert "init_orbit(engine)" in runner
    assert "from pyside_orbit.datagrid import" in runner
    assert re.search(r"^import Nova\.Orbit as Orbit$", view, re.M)
    assert "Orbit.NovaDataGrid {" in view
