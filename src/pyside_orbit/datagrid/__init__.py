# src/pyside_orbit/datagrid/__init__.py
"""NovaDataGrid 配套 Python 数据层（提升库侧：唯一物理实现）。

T58（2026-12-09）自 pyside-nova `pyside_nova.datagrid` 整体迁入：NovaDataGrid 这一
「提升控件」的唯一实现在 pyside-orbit（QML 真身 `Nova/Orbit/Controls/NovaDataGrid.qml`），
其 Python 数据管道随迁，避免「组件在 orbit、数据层在 nova」的半拉子归属。
nova 侧同名包当时降为转发 shim（`pyside_nova.datagrid` → 本包）以保旧代码零改动；
**nova 1.19.0 / T69 起该 shim 已随转发壳整体退场**，请直接用 `pyside_orbit.datagrid`。

与 QML 侧的 ``Nova.Orbit.NovaDataGrid`` 配套使用::

    from pyside_orbit.datagrid import (
        NovaDataGridColumn, NovaDataGridModel,
        NovaDataGridFilterProxy, NovaDataGridPagination, NovaDataGridPagedProxy,
    )

    columns = [
        NovaDataGridColumn("slot", "槽号", width=120),
        NovaDataGridColumn("voltage", "电压(V)", width=120, editable=True,
                           editor="number"),
    ]
    table_model = NovaDataGridModel(columns, rows, row_key="slot")
    pagination = NovaDataGridPagination(page_size=20)
    filter_proxy = NovaDataGridFilterProxy()
    filter_proxy.setSourceModel(table_model)
    paged_proxy = NovaDataGridPagedProxy(pagination)
    paged_proxy.setSourceModel(filter_proxy)
    # 注入 QML：ctx.setContextProperty("tableModel", table_model) ...

零第三方依赖（仅 PySide6），主题令牌不在 Python 侧 —— QML 统一走
``Nova.Services.NovaTheme``。命名统一 ``NovaDataGrid*`` 前缀，避免与
已发布的 QML 类型 ``NovaTable`` 混淆。
"""
from .model import (
    SEVERITY_FIELD,
    NovaDataGridColumn,
    NovaDataGridModel,
    NovaDataGridRoles,
)
from .proxy import (
    NovaDataGridExpandProxy,
    NovaDataGridFilterProxy,
    NovaDataGridGroupProxy,
    NovaDataGridPagedProxy,
    NovaDataGridPagination,
)

__all__ = [
    "SEVERITY_FIELD",
    "NovaDataGridColumn",
    "NovaDataGridExpandProxy",
    "NovaDataGridFilterProxy",
    "NovaDataGridGroupProxy",
    "NovaDataGridModel",
    "NovaDataGridPagedProxy",
    "NovaDataGridPagination",
    "NovaDataGridRoles",
]
