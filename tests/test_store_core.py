# tests/test_store_core.py
# NovaStore P1 核心契约测试：注册 / 摊平 / 受控写 / 订阅 / 守卫 / 诊断 / 销毁。
"""每条测试对应方案 V2.0 的一个可度量出口准则。

刻意**不用** GUI：``QCoreApplication`` 足够（本机全部探针均如此），
只有 QML 绑定那一条起 ``QQmlEngine``。
"""
from __future__ import annotations

import threading

import pytest
from PySide6.QtQml import QQmlComponent, QQmlEngine

from pyside_orbit.store import (
    FieldViolation,
    NovaStore,
    StoreDisposedError,
    StoreHarness,
    StoreRegistrationError,
    action,
    computed,
    store,
)


@store("t:counter")
class Counter(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.value: int = 0
        self.step: int = 1

    @computed("value", "step")
    def next_value(self) -> int:
        return self.value + self.step

    @action
    def bump(self, times: int = 1) -> int:
        self.patch(value=self.value + times * self.step)
        return self.value

    @action
    def boom(self) -> None:
        raise RuntimeError("boom")


@store("t:chain")
class Chain(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.a: int = 1
        self.b: int = 2

    @computed("a", "b")
    def s1(self) -> int:
        return self.a + self.b

    @computed("s1")
    def s2(self) -> int:
        return self.s1 * 2

    @computed("s2")
    def s3(self) -> int:
        return self.s2 + 100


@store("t:cart")
class Cart(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.items: list = []
        self.tax: float = 0.1

    @computed("items", "tax")
    def total(self) -> float:
        return float(sum(self.items)) * (1 + self.tax)

    @action
    def add(self, price: float) -> None:
        self.patch(items=[*self.items, price])


# ------------------------------------------------------------ 注册与摊平
def test_contract_fields_and_store_id(qt_app):
    c = Counter()
    assert c.store_id == "t:counter"
    assert set(c._leaf_fields) == {"value", "step"}
    assert len(c._fields) == 3  # value / step / next_value
    assert c.state == {"value": 0, "step": 1}


def test_chained_computed_is_flattened_three_levels(qt_app):
    c = Chain()
    assert (c.s1, c.s2, c.s3) == (3, 6, 106)
    # 摊平：三层全部直接依赖叶子
    assert c.dependencies()["s2"] == ("a", "b")
    assert c.dependencies()["s3"] == ("a", "b")

    c.a = 10
    assert (c.s1, c.s2, c.s3) == (12, 24, 124), "三层链任一环没刷新都算摊平失败"


def test_computed_dependency_on_missing_field_rejected(qt_app):
    @store("t:broken")
    class Broken(NovaStore):
        def __init__(self) -> None:
            super().__init__()
            self.x: int = 0

        @computed("nope")
        def bad(self) -> int:
            return self.x

    with pytest.raises(StoreRegistrationError, match="未声明字段"):
        Broken()


def test_circular_computed_rejected(qt_app):
    with pytest.raises(StoreRegistrationError, match="循环依赖"):

        @store("t:cyclic")
        class Cyclic(NovaStore):
            def __init__(self) -> None:
                super().__init__()
                self.x: int = 0

            @computed("y")
            def xx(self) -> int:
                return self.x

            @computed("xx")
            def y(self) -> int:
                return self.x


def test_duplicate_store_id_rejected(qt_app):
    with pytest.raises(StoreRegistrationError, match="重复"):

        @store("t:counter")
        class Dup(NovaStore):
            def __init__(self) -> None:
                super().__init__()
                self.v: int = 0


def test_store_inheritance_rejected(qt_app):
    with pytest.raises(StoreRegistrationError, match="单继承"):

        @store("t:child")
        class Child(Counter):  # type: ignore[misc]
            def __init__(self) -> None:
                super().__init__()
                self.extra: int = 0


def test_mixin_rejected(qt_app):
    class Mixin:
        pass

    with pytest.raises(StoreRegistrationError, match="单继承"):

        @store("t:mixed")
        class Mixed(NovaStore, Mixin):  # type: ignore[misc]
            def __init__(self) -> None:
                super().__init__()
                self.v: int = 0


def test_missing_super_init_rejected(qt_app):
    @store("t:nosuper")
    class NoSuper(NovaStore):
        def __init__(self) -> None:  # 故意不调 super()
            self.v = 1

    with pytest.raises(StoreRegistrationError, match="super"):
        NoSuper()


# ------------------------------------------------------------ 受控写
def test_patch_emits_once_per_key_and_filters_equal(qt_app):
    c = Counter()
    hits: list[str] = []
    c.valueChanged.connect(lambda: hits.append("value"))
    c.stepChanged.connect(lambda: hits.append("step"))

    assert c.patch(value=5, step=1) == ["value"]  # step 未变被过滤
    assert hits == ["value"], f"每次 patch 每键只应发一次: {hits}"

    hits.clear()
    assert c.patch(value=5) == []  # 全未变
    assert hits == []


def test_patch_rejects_unknown_and_computed(qt_app):
    c = Counter()
    with pytest.raises(FieldViolation, match="无此字段"):
        c.patch(nope=1)
    with pytest.raises(FieldViolation, match="computed"):
        c.patch(next_value=1)


def test_patch_with_sees_latest_value_and_coalesces(qt_app):
    c = Counter()
    hits: list[int] = []
    c.valueChanged.connect(lambda: hits.append(c.value))

    def mutate(s: Counter) -> int:
        s.value = 1
        assert s.value == 1, "回调内必须读到最新值"
        s.value = 2
        return s.value

    assert c.patch_with(mutate) == 2
    assert c.value == 2
    assert hits == [2], f"回调内多次写只应在收尾补发一次: {hits}"


def test_unknown_field_write_rejected_and_counted(qt_app):
    c = Counter()
    with pytest.raises(FieldViolation, match="无此字段"):
        c.nope = 1
    assert c.diagnostics()["unknown_field_writes"] == 1


def test_non_action_write_counted(qt_app):
    c = Counter()
    before = c.diagnostics()["non_action_writes"]
    c.value = 7
    assert c.diagnostics()["non_action_writes"] == before + 1


def test_action_write_is_not_flagged(qt_app):
    c = Counter()
    before = c.diagnostics()["non_action_writes"]
    c.bump(2)
    assert c.diagnostics()["non_action_writes"] == before, "action 内写不应计为非受控"


def test_cross_thread_write_detected(qt_app):
    c = Counter()
    errors: list[str] = []

    def worker() -> None:
        try:
            c.patch(value=99)
        except BaseException as exc:  # noqa: BLE001 - 记录而非中断测试
            errors.append(repr(exc))

    t = threading.Thread(target=worker)
    t.start()
    t.join()

    assert c.diagnostics()["cross_thread_writes"] >= 1 or bool(errors), (
        f"跨线程写未被检出：counters={c.diagnostics()} errors={errors}"
    )


# ------------------------------------------------------------ 快照与重置
def test_reset_deep_copies_mutable_snapshot(qt_app):
    c = Cart()
    c.items.append(99)  # 原地修改
    assert c.items == [99]
    c.reset()
    assert c.items == [], "reset 必须回到深拷贝快照，而不是「已被改过的同一对象」"
    assert c.total == 0.0


def test_state_is_snapshot_not_live_reference(qt_app):
    c = Cart()
    snap = c.state
    c.items.append(5)
    assert snap["items"] == [], "state 必须是深拷贝快照"
    assert c.state["items"] == [5]


def test_replace_state_requires_every_leaf(qt_app):
    c = Cart()
    with pytest.raises(FieldViolation, match="缺字段"):
        c.replace_state({"items": [1.0]})
    c.replace_state({"items": [2.0], "tax": 0.2})
    assert c.total == pytest.approx(2.4)


# ------------------------------------------------------------ 订阅与销毁
def test_subscribe_then_dispose(qt_app):
    c = Counter()
    seen: list[tuple[str, object]] = []
    sub = c.subscribe(lambda name, value: seen.append((name, value)))
    assert sub.alive

    c.patch(value=3)
    assert seen == [("value", 3)]

    sub.dispose()
    c.patch(value=4)
    assert seen == [("value", 3)], "dispose 后不应再收到回调"
    assert c.diagnostics()["subscriptions"] == 0


def test_subscribe_accepts_field_subset(qt_app):
    c = Counter()
    seen: list[str] = []
    sub = c.subscribe(lambda name, _v: seen.append(name), fields=("step",))
    c.patch(value=1, step=5)
    sub.dispose()
    assert seen == ["step"]


def test_subscribe_computed_rejected(qt_app):
    c = Counter()
    with pytest.raises(FieldViolation, match="computed"):
        c.subscribe(lambda n, v: None, fields=("next_value",))


def test_dispose_blocks_writes(qt_app):
    c = Counter()
    sub = c.subscribe(lambda n, v: None)
    c.dispose()
    assert c.disposed
    assert not sub.alive
    with pytest.raises(StoreDisposedError):
        c.patch(value=1)
    with pytest.raises(StoreDisposedError):
        c.value = 2
    assert c.diagnostics()["writes_after_dispose"] >= 1
    c.dispose()  # 幂等


# ------------------------------------------------------------ actions / ctx
def test_action_context_after_hook(qt_app):
    c = Counter()
    seen: list[tuple[str, object]] = []
    c.on_action(lambda ctx: ctx.after(lambda result: seen.append((ctx.name, result))))

    assert c.bump(3) == 3
    assert seen == [("bump", 3)]


def test_action_context_error_hook_and_reraise(qt_app):
    c = Counter()
    errors: list[BaseException] = []
    c.on_action(lambda ctx: ctx.on_error(errors.append))

    with pytest.raises(RuntimeError, match="boom"):
        c.boom()
    assert len(errors) == 1


def test_hook_exception_is_isolated(qt_app):
    c = Counter()
    c.on_action(lambda ctx: ctx.after(lambda _r: (_ for _ in ()).throw(ValueError("hook"))))
    assert c.bump(1) == 1, "回调异常不得打断 action"
    assert c.diagnostics()["hook_errors"] >= 1


def test_on_action_handle_can_be_disposed(qt_app):
    c = Counter()
    seen: list[str] = []
    handle = c.on_action(lambda ctx: seen.append(ctx.name))
    c.bump()
    handle.dispose()
    c.bump()
    assert seen == ["bump"]


# ------------------------------------------------------------ 诊断与测试台
def test_diagnostics_has_required_keys(qt_app):
    c = Counter()
    diag = c.diagnostics()
    for key in (
        "store_id",
        "fields",
        "computed",
        "subscriptions",
        "non_action_writes",
        "cross_thread_writes",
        "unknown_field_writes",
        "notify_total",
        "subscriber_cost_max",
        "violations_tail",
    ):
        assert key in diag, f"diagnostics 缺 {key}"


def test_notify_stats_recorded(qt_app):
    c = Counter()
    c.patch(value=1, step=2)
    diag = c.diagnostics()
    assert diag["notify_max_batch"] == 2
    assert diag["notify_total"] >= 2


def test_store_harness_records_and_actions(qt_app):
    with StoreHarness(Counter) as h:
        h.store.bump(2)
        assert h.actions() == ["bump"]
        assert h.changed("value") == 1
        assert h.values("value") == [2]
        assert h.state()["value"] == 2
        assert h.diagnostics()["store_id"] == "t:counter"


# ------------------------------------------------------------ QML 绑定回归
def test_qml_computed_binding_updates_after_patch(qt_app):
    """patch 后 QML 的 computed 绑定必须刷新（防 blockSignals 定格）。

    这是 P0 实测发现的关键：只补发叶子信号**不够**，Qt 的 computed 绑定走的是
    自己的 changed，所以 ``_batch`` 收尾必须再补发每个 computed。本测试锁死这一点。
    """
    cart = Cart()
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("cart", cart)
    comp = QQmlComponent(engine)
    comp.setData(
        b"import QtQml\n"
        b"QtObject {\n"
        b"  property real total: cart.total\n"
        b"  property int count: cart.items.length\n"
        b"}",
        "inline.qml",
    )
    root = comp.create()
    try:
        assert root is not None, comp.errorString()
        assert root.property("total") == 0.0

        cart.add(10.0)
        qt_app.processEvents()
        assert root.property("count") == 1
        assert root.property("total") == pytest.approx(11.0), (
            "patch 后 computed 绑定定格：_batch 收尾漏了补发 computed 的 changed"
        )

        cart.patch(tax=0.5)
        qt_app.processEvents()
        assert root.property("total") == pytest.approx(15.0)
    finally:
        del root
        del comp
        del engine
