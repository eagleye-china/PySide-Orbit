# tests/test_store_governance.py
# NovaStore P2：审计 / 预算 / 静态扫描 / 诊断扩展。
from __future__ import annotations

import pytest

from pyside_orbit.store import (
    AuditPlugin,
    BudgetPlugin,
    BudgetReport,
    NovaStore,
    StoreRegistry,
    action,
    computed,
    store,
)
from pyside_orbit.store.scan import scan_text


@store("t:profile")
class Profile(NovaStore):
    __audit_fields__ = ("name", "phone", "age")

    def __init__(self) -> None:
        super().__init__()
        self.name: str = ""
        self.phone: str = ""
        self.age: int = 0

    @computed("age")
    def adult(self) -> bool:
        return self.age >= 18

    @action
    def update(self, name: str, phone: str, age: int) -> None:
        self.patch(name=name, phone=phone, age=age)

    @action
    def fail(self) -> None:
        raise ValueError("nope")


@pytest.fixture
def fresh_plugins(qt_app):
    before = tuple(StoreRegistry.plugins())
    yield
    StoreRegistry._plugins[:] = list(before)  # noqa: SLF001 - 测试隔离


# ------------------------------------------------------------------ 审计
def test_audit_records_success(fresh_plugins):
    audit = AuditPlugin()
    StoreRegistry.use(audit)
    p = Profile()
    p.update("nora", "13800000000", 20)

    records = audit.records()
    assert len(records) == 1
    record = records[0]
    assert (record.store_id, record.action, record.ok) == ("t:profile", "update", True)
    assert record.elapsed_ms >= 0
    assert record.payload == {}, "未开 payload 时不应记录任何字段"


def test_audit_records_failure(fresh_plugins):
    audit = AuditPlugin()
    StoreRegistry.use(audit)
    p = Profile()
    with pytest.raises(ValueError, match="nope"):
        p.fail()
    assert audit.records()[-1].ok is False
    assert "nope" in (audit.records()[-1].error or "")


def test_audit_payload_whitelist_and_mask(fresh_plugins):
    audit = AuditPlugin(payload=True)
    StoreRegistry.use(audit)
    p = Profile()
    p.update("nora", "13800000000", 20)

    payload = audit.records()[-1].payload
    assert payload["name"] == "nora"
    assert payload["age"] == 20
    assert payload["phone"] == "***", "敏感字段即使声明也必须脱敏"


def test_audit_sink_receives_records(fresh_plugins):
    seen: list = []
    StoreRegistry.use(AuditPlugin(sink=seen.append))
    Profile().update("a", "", 1)
    assert len(seen) == 1


# ------------------------------------------------------------------ 预算
def test_budget_warn_threshold(fresh_plugins):
    reports: list[BudgetReport] = []
    StoreRegistry.use(BudgetPlugin(warn=2, error=10, sink=reports.append))
    p = Profile()
    p.update("a", "b", 1)  # action 内一次 patch 3 个字段 > warn 2
    assert reports and reports[-1].level == "warn"
    assert p.diagnostics()["budget_warnings"] >= 1


def test_budget_error_threshold(fresh_plugins):
    reports: list[BudgetReport] = []
    StoreRegistry.use(BudgetPlugin(warn=1, error=2, sink=reports.append))
    Profile().update("a", "b", 1)
    assert reports[-1].level == "error"


def test_budget_rejects_bad_thresholds():
    with pytest.raises(ValueError):
        BudgetPlugin(warn=10, error=5)


# ------------------------------------------------------------- 静态扫描
def test_scan_flags_pinia_names():
    issues = scan_text("s.$patch({'a': 1})\n", "bad.py")
    assert [i.rule for i in issues] == ["pinia-name"]


def test_scan_allows_exempt_line():
    assert scan_text("s.$patch({})  # pinia-name-ok\n", "ok.py") == []


def test_scan_flags_computed_subscription():
    code = (
        "class S:\n"
        "    @computed('a')\n"
        "    def total(self): ...\n"
        "\n"
        "print(obj.totalChanged.connect(cb))\n"
    )
    issues = scan_text(code, "bad.py")
    assert [i.rule for i in issues] == ["computed-sub"]


def test_scan_flags_qtqmlfeatures_in_stores_dir():
    code = "from PySide6.QtQmlFeatures import auto_properties\n"
    assert scan_text(code, "app/stores/x.py", in_stores_dir=True)[0].rule == "qtqml-direct"
    assert scan_text(code, "app/other/x.py", in_stores_dir=False) == []


# --------------------------------------------------------------- 诊断扩展
def test_diagnostics_extended_keys(qt_app):
    p = Profile()
    diag = p.diagnostics()
    assert diag["notify_per_loop_max"] >= 0
    assert diag["degraded"] is False
    assert "budget_warnings" in diag and "budget_errors" in diag


def test_store_plugin_protocol_check():
    class NotAPlugin:
        pass

    with pytest.raises(TypeError):
        StoreRegistry.use(NotAPlugin())
