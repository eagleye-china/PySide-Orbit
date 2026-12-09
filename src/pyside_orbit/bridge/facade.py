# src/pyside_orbit/bridge/facade.py
# 桥接层第 2 件：QObject 门面 —— 只编排，不写 SQL、不碰连接。
"""``NovaEntityFacade`` —— QML 眼里的"一个可编辑数据集"。

## 它被严格限定在四种动作

1. 接住 QML 的调用请求；
2. 在入口做校验/类型转换（``validators``）；
3. 把 IO 交给线程池（``workers``）；
4. 把结果喂回模型、发信号通知界面。

**不 import 驱动，不写 SQL，不持有会话。** 它唯一从 ``db`` 拿的是"开一个事务单元"
这件事，而那件事已经被 ``run_in_uow`` 封装到工作线程里去了。

## 三条状态纪律

* **提交失败不清空 Delta。** 用户的 20 行改动不能因为一次网络抖动就蒸发；
  ``busy`` 复位、``errorRaised`` 报错、改动原样留在界面上重试。
* **提交中禁止重复提交。** ``busy`` 守卫挡住连点；这也避免了"同一份 Delta 提交
  两次"造成的双写。
* **每个 Slot 自己 try/except。** 全局异常钩子只能"记录并兜底"，它救不回界面
  状态（按钮卡在 loading、脏标记不消失）。所以入口这一层必须自己收口。

## QML 侧典型用法

.. code-block:: qml

    ListView {
        model: facade.records
        delegate: Rectangle {
            required property int status        // 0 正常 1 新增 2 修改 3 删除
            required property string rowKey
            required property string title
        }
    }
    Button { text: qsTr("保存全部 (%1)").arg(facade.dirtyCount); onClicked: facade.commitAll() }
    Button { text: qsTr("撤销改动"); enabled: facade.dirty; onClicked: facade.cancelAll() }
"""
from __future__ import annotations

import logging
from typing import Any

from PySide6.QtCore import Property, QObject, Signal, Slot

from ..db import NovaDatabase
from ..models import NovaRecordModel
from ..repositories import NovaAuditEntry, NovaRepository
from ..workers import NovaTaskError, NovaTaskPool, NovaTaskRejectedError, run_in_uow
from .validators import NovaValidation, NovaValidator

log = logging.getLogger("pyside_orbit.bridge")


class NovaEntityFacade(QObject):
    """一张表在 QML 侧的完整可编辑视图。

    Args:
        database: 数据层门面（只用于开事务单元与释放线程连接）。
        repository: 该表的仓储（``NovaRepository``）。
        columns: 可编辑列；默认取仓储的可写列。
        page_size: 每次异步取多少行。
        key_field: 主键列名；默认取仓储的主键。
        validator: 入口校验器（``NovaValidator``）。
        pool: 线程池；不传则自建（随门面析构）。
        order: ``ORDER BY`` 片段（走白名单校验）。
        where / params: 固定的过滤条件（如租户/项目隔离）。
        actor: 写审计时记录的操作者。
        scope: 草稿分区名（与 ``pending_store`` 配套）。
        pending_store: ``NovaPendingStore``，给了才具备草稿能力。
    """

    busyChanged = Signal()
    pendingChanged = Signal()
    errorRaised = Signal(str)
    validationFailed = Signal("QVariantMap")     # {field: message}
    committed = Signal("QVariantMap")            # {inserted, updated, deleted, summary}
    pageLoaded = Signal(int)                     # 一整页到达，参数是整表 total

    # 注意：信号名不能与 Property 同名。`loaded` 已经是 Property（已加载行数），
    # 若再声明 `loaded = Signal(int)`，Property 装饰器后执行会直接覆盖掉 Signal，
    # 运行期 `self.loaded.emit(...)` 变成 `int.emit` → AttributeError。

    def __init__(self, database: NovaDatabase, repository: NovaRepository, *,
                 columns: Any = None, page_size: int = 100, key_field: str = "",
                 validator: NovaValidator | None = None, pool: NovaTaskPool | None = None,
                 order: str = "", where: str = "", params: Any = (),
                 actor: str = "", scope: str = "", pending_store: Any = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._db = database
        self._repo = repository
        self._validator = validator
        self._order = order
        self._where = where
        self._params = tuple(params)
        self._actor = actor
        self._scope = scope
        self._pending = pending_store
        self._busy = False
        self._loading = False

        cols = list(columns) if columns else list(repository.columns)
        if not cols:
            raise ValueError("NovaEntityFacade 需要 columns 或仓储的可写列")
        self._key_field = key_field or repository.primary_key

        self._model = NovaRecordModel(cols, key_field=self._key_field,
                                      page_size=page_size, parent=self)
        self._model.moreRequested.connect(self._on_more)
        self._model.pendingChanged.connect(self.pendingChanged.emit)

        self._pool = pool or NovaTaskPool(database=database, parent=self)
        self._owns_pool = pool is None

    # ── 暴露给 QML ───────────────────────────────────────────────
    @Property(QObject, constant=True)
    def records(self) -> NovaRecordModel:
        return self._model

    @Property(bool, notify=busyChanged)
    def busy(self) -> bool:
        return self._busy

    @Property(bool, notify=pendingChanged)
    def dirty(self) -> bool:
        return self._model.dirty

    @Property(int, notify=pendingChanged)
    def dirtyCount(self) -> int:
        return self._model.dirtyCount

    @Property(int, notify=pendingChanged)
    def total(self) -> int:
        return self._model.total

    @Property(int, notify=pendingChanged)
    def loaded(self) -> int:
        return self._model.loaded

    @Property(str, notify=pendingChanged)
    def statusText(self) -> str:
        if self._busy:
            return "提交中…"
        count = self._model.dirtyCount
        return f"{count} 项待提交" if count else "已是最新"

    @Property(str, constant=True)
    def keyField(self) -> str:
        return self._key_field

    # ── 加载 ─────────────────────────────────────────────────────
    @Slot()
    def bootstrap(self) -> None:
        """首次装载（或强制重载）：清空后立刻请求第一页。"""
        self._model.reload()
        self._model.fetchMore()

    @Slot()
    def refresh(self) -> None:
        self.bootstrap()

    @Slot()
    def loadMore(self) -> None:
        self._model.fetchMore()

    def _on_more(self, offset: int, limit: int) -> None:
        if self._loading:
            return
        self._loading = True
        order, where, params = self._order, self._where, self._params
        repo = self._repo

        def job() -> dict[str, Any]:
            page = repo.page(offset, limit, where=where, params=params, order=order)
            return {"rows": page.rows, "total": page.total, "offset": offset}

        try:
            self._pool.submit(job, on_done=self._on_page, on_error=self._on_load_error)
        except NovaTaskRejectedError as exc:
            self._loading = False
            self._model.failLoad(str(exc))
            self.errorRaised.emit(str(exc))

    def _on_page(self, data: Any) -> None:
        self._loading = False
        if not isinstance(data, dict):
            return
        self._model.appendPage(data.get("rows") or [], int(data.get("total") or 0))
        self.pageLoaded.emit(int(data.get("total") or 0))

    def _on_load_error(self, error: NovaTaskError) -> None:
        self._loading = False
        self._model.failLoad(error.brief())
        self.errorRaised.emit(error.brief())

    # ── 编辑 ─────────────────────────────────────────────────────
    @Slot(int, str, "QVariant", result=bool)
    def setField(self, row: int, name: str, value: Any) -> bool:
        try:
            value = self._coerce(name, value)
        except ValueError as exc:
            self.errorRaised.emit(str(exc))
            return False
        return self._model.setField(row, name, value)

    @Slot("QVariantMap", result=int)
    def appendRow(self, values: dict) -> int:
        payload = dict(values or {})
        check = self._validate(payload, partial=True)
        if check is not None and not check.ok:
            self.validationFailed.emit(dict(check.field_errors))
            self.errorRaised.emit(check.message())
            return -1
        if check is not None:
            payload = check.clean
        return self._model.appendRow(payload)

    @Slot(int, result=bool)
    def removeRow(self, row: int) -> bool:
        return self._model.removeRow(row)

    @Slot(int, result=bool)
    def restoreRow(self, row: int) -> bool:
        return self._model.restoreRow(row)

    @Slot()
    def cancelAll(self) -> None:
        if self._busy:
            self.errorRaised.emit("正在提交，暂不能撤销")
            return
        self._model.cancelAll()
        self.dropDraft()

    # ── 提交 ─────────────────────────────────────────────────────
    @Slot()
    def commitAll(self) -> None:
        if self._busy:
            return
        payload = self._model.deltaPayload()
        if not any(payload.get(k) for k in ("created", "updated", "deleted")):
            return
        check = self._validate_all(payload)
        if check is not None and not check.ok:
            self.validationFailed.emit(dict(check.field_errors))
            self.errorRaised.emit(check.message())
            return

        self._set_busy(True)
        actor, repo = self._actor, self._repo

        def job(uow) -> Any:
            return repo.apply_delta(payload, actor=actor, uow=uow)

        try:
            self._pool.submit(run_in_uow(self._db, job), on_done=self._on_committed,
                              on_error=self._on_commit_error)
        except NovaTaskRejectedError as exc:
            self._set_busy(False)
            self.errorRaised.emit(str(exc))

    def _on_committed(self, result: Any) -> None:
        keys = getattr(result, "created_keys", {}) or {}
        self._model.commitSucceeded(keys)
        self._set_busy(False)
        self.dropDraft()
        self.committed.emit({
            "inserted": getattr(result, "inserted", 0),
            "updated": getattr(result, "updated", 0),
            "deleted": getattr(result, "deleted", 0),
            "summary": getattr(result, "summary", lambda: "")(),
        })

    def _on_commit_error(self, error: NovaTaskError) -> None:
        # 关键：Delta 原样保留，用户改动不丢，可直接重试。
        self._set_busy(False)
        log.warning("提交失败：%s", error)
        self.errorRaised.emit(error.brief())

    def _set_busy(self, value: bool) -> None:
        if self._busy != value:
            self._busy = value
            self.busyChanged.emit()
            self.pendingChanged.emit()

    # ── 草稿（本地优先） ─────────────────────────────────────────
    @Slot()
    def saveDraft(self) -> bool:
        if self._pending is None or not self._scope:
            return False
        payload = self._model.deltaPayload()
        if not any(payload.get(k) for k in ("created", "updated", "deleted")):
            self.dropDraft()
            return False
        self._pending.save(self._scope, payload)
        return True

    @Slot(result=bool)
    def restoreDraft(self) -> bool:
        """把上次未提交的草稿灌回界面（行数据与状态一起还原）。"""
        if self._pending is None or not self._scope:
            return False
        draft = self._pending.load(self._scope)
        if draft is None or draft.is_empty:
            return False
        self._model.applyDraft(draft.payload)
        return True

    @Slot()
    def dropDraft(self) -> None:
        if self._pending is not None and self._scope:
            self._pending.drop(self._scope)

    @Slot(result=bool)
    def hasDraft(self) -> bool:
        if self._pending is None or not self._scope:
            return False
        draft = self._pending.load(self._scope)
        return draft is not None and not draft.is_empty

    # ── 审计 ─────────────────────────────────────────────────────
    @Slot(int, result="QVariantList")
    def auditHistory(self, limit: int = 20) -> list[dict]:
        audit = getattr(self._repo, "audit", None)
        if audit is None:
            return []
        try:
            entries: list[NovaAuditEntry] = audit.tail(limit, table=self._repo.table)
        except Exception as exc:  # noqa: BLE001
            self.errorRaised.emit(f"读取审计失败：{exc}")
            return []
        return [
            {"ts": e.ts, "actor": e.actor, "action": e.action, "recordId": e.record_id,
             "before": e.before or {}, "after": e.after or {},
             "diff": {k: [v[0], v[1]] for k, v in e.diff().items()}}
            for e in entries
        ]

    # ── 收尾 ─────────────────────────────────────────────────────
    def shutdown(self) -> None:
        if self._owns_pool:
            self._pool.shutdown()

    def _coerce(self, name: str, value: Any) -> Any:
        """单字段类型转换（不卡必填 —— 用户正在改这一格）。"""
        if self._validator is None:
            return value
        ok, clean, message, _code = self._validator.check_value(name, value)
        if not ok:
            raise ValueError(message)
        return clean

    def _validate(self, payload: dict[str, Any], *, partial: bool = False
                  ) -> NovaValidation | None:
        if self._validator is None:
            return None
        result = self._validator.validate(payload)
        if partial and not result.ok:
            # 新增行允许"必填项暂时为空"（用户边输边存），其余（类型/枚举/范围/
            # 长度）仍然硬拦 —— 否则超长标题会一路直落数据库。
            hard = {k: v for k, v in result.codes.items() if v != "required"}
            if not hard:
                return NovaValidation(ok=True, clean=result.clean,
                                      errors=(), field_errors={})
        return result

    def _validate_all(self, payload: dict[str, Any]) -> NovaValidation | None:
        if self._validator is None:
            return None
        created = payload.get("created") or []
        errors: list[str] = []
        field_errors: dict[str, str] = {}
        for row in created:
            result = self._validator.validate({k: v for k, v in row.items() if k != "_key"})
            if not result.ok:
                errors.extend(result.errors)
                field_errors.update(result.field_errors)
        if not errors:
            return NovaValidation(ok=True)
        return NovaValidation(ok=False, errors=tuple(errors), field_errors=field_errors)
