# src/pyside_orbit/models/record_model.py
# 模型层第 2 件：分页懒加载 + 增量刷新 + 未提交标记的 Qt 列表模型。
"""``NovaRecordModel`` —— 让 10 万行数据"首屏瞬时、改一行只重绘一行"。

## 它不做什么

* **不 import 数据库。** 分页数据从哪来由宿主注入：桥接层异步拉好一页，调
  ``appendPage`` 推进来。模型对 SQL / 连接 / 线程一无所知 —— 这也是它能被单测
  覆盖的原因（用假数据就能跑完整状态机）。
* **不持有未提交改动的渲染逻辑。** 它只给每行一个 ``status`` 整数
  （0 正常 / 1 新增 / 2 修改 / 3 删除），标什么颜色、画不画删除线是 QML 的事。

## 它做的四件事

**1）分页懒加载。** 覆盖 ``canFetchMore`` / ``fetchMore``；首次展示时 ``_total``
未知（-1），于是立刻可取，取回后按真实总数决定是否还能取。加载中 ``_loading``
置真挡住重入 —— ListView 在滚动时会高频询问 ``canFetchMore``，不挡就是请求风暴。

**2）单行刷新。** 改一个字段只 emit 一行的 ``dataChanged``（带具体 role），
不 reset、不重排、不丢选中。

**3）未提交改动（Delta）。** 改字段、加行、删行都只落内存，``dirtyCount`` 实时
可读；``commitSucceeded`` 之后才清零。

**4）撤销。** ``cancelAll()`` 不重新查库：新增行摘掉、修改还原旧值、删除恢复
标记。**没有网络/数据库往返**，所以"撤销"在断网时照样瞬间生效。

## 线程约定

模型只能在 GUI 线程被写（Qt 模型的铁律）。后台线程的产物必须经 Signal 回到主
线程再调 ``appendPage`` / ``commitSucceeded`` —— 桥接层已经这么做了。
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, Qt, Signal, Slot

from .delta import (
    STATUS_CLEAN,
    STATUS_DELETED,
    STATUS_LABELS,
    NovaDeltaSet,
)

PageLoader = Callable[[int, int], tuple[list[dict[str, Any]], int]]


class NovaRecordRoles:
    """模型 role 常量（列 role 从 ``COLUMN_BASE`` 起按声明顺序分配）。"""

    StatusRole = Qt.ItemDataRole.UserRole + 1
    KeyRole = Qt.ItemDataRole.UserRole + 2
    COLUMN_BASE = Qt.ItemDataRole.UserRole + 100


class NovaRecordModel(QAbstractListModel):
    """分页 + Delta 的列表模型。

    ::

        model = NovaRecordModel(["title", "done", "prio"], key_field="id", page_size=100)
        model.moreRequested.connect(facade._load_page)     # 由桥接层异步拉取
        model.appendPage(rows, total)
        model.setField(0, "done", 1)
        model.deltaPayload()        # 喂给 repo.apply_delta

    Args:
        columns: 列名（同时是 QML 里的 role 名，故必须是合法标识符）。
        key_field: 主键列名；新增行在该列上暂时为空，提交成功后回填。
        page_size: 每次请求的行数。
        parent: Qt 父对象。
    """

    rowsChanged = Signal()
    pendingChanged = Signal()
    moreRequested = Signal(int, int)     # offset, limit
    loadFailed = Signal(str)

    def __init__(self, columns: Sequence[str], *, key_field: str = "id",
                 page_size: int = 100, parent: Any = None) -> None:
        super().__init__(parent)
        cols = tuple(str(c) for c in columns)
        for col in cols:
            if not col.isidentifier():
                raise ValueError(f"列名必须是合法标识符（QML role）：{col!r}")
        if key_field not in cols:
            cols = (*cols, key_field)
        self._columns = cols
        self._key_field = key_field
        self._page_size = max(1, int(page_size))
        self._role_of = {c: NovaRecordRoles.COLUMN_BASE + i for i, c in enumerate(cols)}
        self._col_of_role = {v: k for k, v in self._role_of.items()}

        self._rows: list[dict[str, Any]] = []
        self._keys: list[str] = []
        self._delta = NovaDeltaSet()
        self._total = -1            # -1 = 未知（首次取数前）
        self._loading = False
        self._tmp_seq = 0
        self._loader: PageLoader | None = None

    # ── QAbstractListModel 契约 ─────────────────────────────────
    def rowCount(self, parent: QModelIndex | None = None) -> int:
        if parent is not None and parent.isValid():
            return 0
        return len(self._rows)

    def roleNames(self) -> dict[int, bytes]:
        names = {role: col.encode() for col, role in self._role_of.items()}
        # role 名取 ``editStatus`` 而不是 ``status``：业务表自己几乎一定有一列叫
        # status（工单状态、订单状态…），同名会让 QML 里 ``model.status`` 撞车 ——
        # 一个读的是"编辑态"，一个读的是"业务态"，排查起来极难。
        names[NovaRecordRoles.StatusRole] = b"editStatus"
        names[NovaRecordRoles.KeyRole] = b"rowKey"
        return names

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self._rows)):
            return None
        if role == NovaRecordRoles.StatusRole:
            return self._delta.status_of(self._keys[index.row()])
        if role == NovaRecordRoles.KeyRole:
            return self._keys[index.row()]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            # display 回落到首列：QML 里 `text: model.display` 也能用
            return self._rows[index.row()].get(self._columns[0])
        col = self._col_of_role.get(role)
        if col is None:
            return None
        return self._rows[index.row()].get(col)

    def flags(self, index: QModelIndex):
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        return base

    # ── 分页 ─────────────────────────────────────────────────────
    def canFetchMore(self, parent: QModelIndex | None = None) -> bool:
        if parent is not None and parent.isValid():
            return False
        if self._loading:
            return False
        return self._total < 0 or len(self._rows) < self._total

    def fetchMore(self, parent: QModelIndex | None = None) -> None:
        if not self.canFetchMore(parent):
            return
        self._loading = True
        if self._loader is not None:
            try:
                rows, total = self._loader(len(self._rows), self._page_size)
            except Exception as exc:  # noqa: BLE001 - 同步 loader 仅用于测试/小数据
                self.failLoad(str(exc))
                return
            self.appendPage(rows, total)
            return
        self.moreRequested.emit(len(self._rows), self._page_size)

    def setPageLoader(self, loader: PageLoader | None) -> None:
        """注入同步取页函数（测试 / 内存数据用）；生产走 ``moreRequested`` 异步路径。"""
        self._loader = loader

    @Slot("QVariantList", int)
    def appendPage(self, rows: list, total: int) -> None:
        """追加一页（由桥接层在 GUI 线程调用）。``total`` 为整表总数。"""
        rows = [dict(r) for r in (rows or [])]
        self._loading = False
        if total is not None and int(total) >= 0:
            self._total = int(total)
        if not rows:
            if self._total < 0:
                self._total = len(self._rows)
            self.rowsChanged.emit()
            return
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(rows) - 1)
        for row in rows:
            self._rows.append(row)
            self._keys.append(self._key_of(row))
        self.endInsertRows()
        if self._total < 0:
            self._total = len(self._rows)
        self.rowsChanged.emit()

    @Slot(int)
    def endLoad(self, total: int) -> None:
        """标记本轮加载结束（无数据也要落 total，否则会无限重试）。"""
        self._loading = False
        if total is not None and int(total) >= 0:
            self._total = int(total)
        elif self._total < 0:
            self._total = len(self._rows)
        self.rowsChanged.emit()

    @Slot(str)
    def failLoad(self, message: str) -> None:
        """加载失败：解锁重入并把错误抛给界面（不清已有数据）。"""
        self._loading = False
        self.loadFailed.emit(message)

    @Property(bool, notify=rowsChanged)
    def loading(self) -> bool:
        return self._loading

    @Property(bool, notify=rowsChanged)
    def hasMore(self) -> bool:
        return self.canFetchMore(None)

    # ── 清空 / 重载 ──────────────────────────────────────────────
    @Slot()
    def reload(self) -> None:
        """清空行与未提交改动，回到"未知总数"——下次滚动会重新拉首页。"""
        self.beginResetModel()
        self._rows.clear()
        self._keys.clear()
        self._delta.clear()
        self._total = -1
        self._loading = False
        self.endResetModel()
        self.rowsChanged.emit()
        self.pendingChanged.emit()

    # ── 编辑 ─────────────────────────────────────────────────────
    @Slot(int, str, "QVariant", result=bool)
    def setField(self, row: int, name: str, value: Any) -> bool:
        """改一个单元格：只 emit 该行的相关 role，并登记 Delta。"""
        if not (0 <= row < len(self._rows)) or name not in self._role_of:
            return False
        old = self._rows[row].get(name)
        if old == value:
            return False
        self._rows[row][name] = value
        self._delta.mark_field(self._keys[row], name, old, value)
        idx = self.index(row)
        self.dataChanged.emit(idx, idx, [self._role_of[name], NovaRecordRoles.StatusRole])
        self.pendingChanged.emit()
        return True

    @Slot("QVariantMap", result=int)
    def appendRow(self, values: dict) -> int:
        """新增一行（仅内存）；返回新行号。"""
        self._tmp_seq += 1
        key = f"tmp:{self._tmp_seq}"
        # 只收下调用方真给了的列：缺省列不出现在 INSERT 里，数据库默认值才生效
        # （给成空串会把 INTEGER NOT NULL DEFAULT 0 覆盖成 ''，SQLite 会报类型错）。
        # 不写空主键：`INSERT INTO t(id) VALUES('')` 在 INTEGER PRIMARY KEY 上直接报
        # datatype mismatch。缺列即"让数据库决定"，这比塞空串安全得多。
        row = {k: v for k, v in (values or {}).items() if k in self._role_of}
        position = len(self._rows)
        self.beginInsertRows(QModelIndex(), position, position)
        self._rows.append(row)
        self._keys.append(key)
        self.endInsertRows()
        self._delta.mark_created(key, row)
        self.rowsChanged.emit()
        self.pendingChanged.emit()
        return position

    @Slot(int, result=bool)
    def removeRow(self, row: int) -> bool:
        """删除一行。

        * 新增行 → **撤销新增**：从界面与新增集合里一起摘掉，不进删除集合
          （对数据库里不存在的行发 DELETE 是彻头彻尾的错误）。
        * 已有行 → 只打删除标记，行仍显示（可撤销）。
        """
        if not (0 <= row < len(self._rows)):
            return False
        key = self._keys[row]
        if self._delta.status_of(key) == STATUS_DELETED:
            return False
        real_delete = self._delta.mark_deleted(key, dict(self._rows[row]))
        if not real_delete:
            self.beginRemoveRows(QModelIndex(), row, row)
            self._rows.pop(row)
            self._keys.pop(row)
            self.endRemoveRows()
            self.rowsChanged.emit()
        else:
            idx = self.index(row)
            self.dataChanged.emit(idx, idx, [NovaRecordRoles.StatusRole])
        self.pendingChanged.emit()
        return True

    @Slot(int, result=bool)
    def restoreRow(self, row: int) -> bool:
        """撤销删除标记（回到"修改"或"正常"态）。"""
        if not (0 <= row < len(self._rows)):
            return False
        if not self._delta.mark_restored(self._keys[row]):
            return False
        idx = self.index(row)
        self.dataChanged.emit(idx, idx, [NovaRecordRoles.StatusRole])
        self.pendingChanged.emit()
        return True

    # ── 提交收敛 ─────────────────────────────────────────────────
    @Slot("QVariantMap")
    def commitSucceeded(self, key_map: dict) -> None:
        """提交成功后：临时 key 换真主键、状态清零、全表刷一次状态 role。"""
        rebind = self._delta.rebind_created(key_map or {})
        for i, key in enumerate(self._keys):
            if key in rebind:
                self._keys[i] = rebind[key]
                self._rows[i][self._key_field] = (key_map or {}).get(key, "")
        self._delta.clear()
        if self._rows:
            self.dataChanged.emit(
                self.index(0), self.index(len(self._rows) - 1),
                [NovaRecordRoles.StatusRole, NovaRecordRoles.KeyRole,
                 self._role_of[self._key_field]],
            )
        self.pendingChanged.emit()

    @Slot()
    def cancelAll(self) -> None:
        """撤销全部未提交改动（纯内存逆操作，不查库、不联网）。"""
        if self._delta.is_empty:
            return
        updated = dict(self._delta.updated)
        created = set(self._delta.created)
        rows: list[dict[str, Any]] = []
        keys: list[str] = []
        for key, row in zip(self._keys, self._rows, strict=False):
            if key in created:
                continue
            if key in updated:
                row = dict(row)
                for name, (old, _new) in updated[key].items():
                    row[name] = old
            rows.append(row)
            keys.append(key)
        self.beginResetModel()
        self._rows = rows
        self._keys = keys
        self._delta.clear()
        self.endResetModel()
        self.rowsChanged.emit()
        self.pendingChanged.emit()

    # ── 查询 / 属性 ──────────────────────────────────────────────
    @Slot(int, result=int)
    def statusOf(self, row: int) -> int:
        if 0 <= row < len(self._keys):
            return self._delta.status_of(self._keys[row])
        return STATUS_CLEAN

    @Slot(int, result=str)
    def statusLabel(self, row: int) -> str:
        return STATUS_LABELS.get(self.statusOf(row), "")

    @Slot(str, result=int)
    def rowForKey(self, key: str) -> int:
        return self._index_of(key)

    @Slot(int, result="QVariantMap")
    def rowData(self, row: int) -> dict:
        return dict(self._rows[row]) if 0 <= row < len(self._rows) else {}

    @Slot(result="QVariantMap")
    def deltaPayload(self) -> dict:
        """当前 Delta 的载荷（可直接喂 ``repo.apply_delta`` / 存草稿）。"""
        return self._delta.to_payload()

    @Slot(result="QVariantMap")
    def deltaCounts(self) -> dict:
        return self._delta.counts

    @Slot("QVariantMap")
    def applyDraft(self, payload: dict) -> None:
        """把草稿载荷灌回行数据与状态（行已加载的前提下）。

        草稿里三类信息都要重放：``updated`` 的新值写回单元格、``created`` 的行补
        进列表尾部（它们还没落库，主键仍是临时 key）、``deleted`` 由 Delta 决定
        状态角色。这样"关掉应用再打开"看到的就是关之前那一刻的界面。
        """
        self.beginResetModel()
        self._delta = NovaDeltaSet.from_payload(payload)
        for key, fields in self._delta.updated.items():
            idx = self._index_of(key)
            if idx < 0:
                continue
            for name, (_old, new) in fields.items():
                if name in self._role_of:
                    self._rows[idx][name] = new
        for key, body in self._delta.created.items():
            if self._index_of(key) >= 0:
                continue
            self._rows.append({k: v for k, v in body.items() if k in self._role_of})
            self._keys.append(key)
        self.endResetModel()
        self.rowsChanged.emit()
        self.pendingChanged.emit()

    def _index_of(self, key: str) -> int:
        try:
            return self._keys.index(str(key))
        except ValueError:
            return -1

    @Property(int, notify=pendingChanged)
    def dirtyCount(self) -> int:
        return self._delta.dirty_count

    @Property(bool, notify=pendingChanged)
    def dirty(self) -> bool:
        return not self._delta.is_empty

    @Property(int, notify=rowsChanged)
    def total(self) -> int:
        return self._total if self._total >= 0 else len(self._rows)

    @Property(int, notify=rowsChanged)
    def loaded(self) -> int:
        return len(self._rows)

    @Property("QVariantList", constant=True)
    def columns(self) -> list[str]:
        return list(self._columns)

    @Property(str, constant=True)
    def keyField(self) -> str:
        return self._key_field

    @property
    def delta(self) -> NovaDeltaSet:
        """Python 侧直接访问（测试 / 桥接对账用）。"""
        return self._delta

    # ── 内部 ─────────────────────────────────────────────────────
    def _key_of(self, row: Mapping[str, Any]) -> str:
        value = row.get(self._key_field)
        if value in (None, ""):
            self._tmp_seq += 1
            return f"tmp:{self._tmp_seq}"
        return str(value)
