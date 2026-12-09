# tests/test_qtqmlfeatures_contract.py
# P0 · QtQmlFeatures 行为合同测试（NovaStore 设计地基）
"""锁死 NovaStore 依赖的六条 Qt 行为。

这不是「测 Qt」，而是**把我们的设计假设钉在版本上**：`pyside_orbit.store` 的
每一个实现决策（摊平依赖、只订阅叶子、patch 不用 blockSignals 收尾、单继承、
不动态加字段）都建立在下面某一条「当前行为」之上。Qt 一旦改了其中之一，
本文件先红——它比跑一遍业务用例更早、更准地告诉我们「哪条假设失效了」。

约定：断言的是 **6.12.0 的现状**，包括其中三条「缺陷行为」。若某天失败，
**先读该测试的注释再改实现**，不要直接把断言改成实际值。

对应方案：``output/novastore-*/NovaStore-Pinia契约落地实施方案-V2.0.md`` §2.2 / §12.2。
"""
from __future__ import annotations

import pytest
from PySide6 import QtQmlFeatures
from PySide6.QtCore import QObject

pytest.importorskip("PySide6.QtQmlFeatures", reason="QtQmlFeatures 自 PySide6 6.12.0 起提供")


def _prop_names(obj: QObject) -> list[str]:
    mo = obj.metaObject()
    return [mo.property(i).name() for i in range(mo.propertyCount())]


def _prop_type(obj: QObject, name: str) -> str:
    mo = obj.metaObject()
    for i in range(mo.propertyCount()):
        prop = mo.property(i)
        if prop.name() == name:
            return str(prop.typeName())
    raise AssertionError(f"属性不存在：{name}")


# ---------------------------------------------------------------- 1 属性注册
def test_auto_properties_registers_init_fields_with_signals(qt_app):
    """`__init__` 里赋值的字段应变成 Q_PROPERTY + `xxxChanged`，类型由初值推导。

    失效含义：装饰器不再从实例赋值捕获字段 → NovaStore 的「声明即注册」范式崩塌。
    """

    @QtQmlFeatures.auto_properties
    class Sample(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.count: int = 0
            self.name: str = ""
            self.flag: bool = False
            self.ratio: float = 0.0
            self.items: list = []

    obj = Sample()
    names = _prop_names(obj)
    for field in ("count", "name", "flag", "ratio", "items"):
        assert field in names, f"{field} 未注册为属性：{names}"
        assert hasattr(obj, f"{field}Changed"), f"{field}Changed 信号缺失"

    assert _prop_type(obj, "count") == "int"
    assert _prop_type(obj, "name") == "QString"
    assert _prop_type(obj, "flag") == "bool"
    assert _prop_type(obj, "ratio") == "double"

    # 同值赋值不发信号：NovaStore 的 patch 依赖这条来做「未变字段过滤」。
    hits: list[int] = []
    obj.countChanged.connect(lambda: hits.append(1))
    obj.count = 0
    assert hits == [], "同值赋值却发出了信号，patch 的过滤逻辑需要重估"
    obj.count = 1
    assert len(hits) == 1


# ------------------------------------------------------------------ 2 只读
def test_computed_property_is_read_only(qt_app):
    """`@computed` 生成的属性必须拒绝赋值（AttributeError）。

    失效含义：getter 可被外部覆盖 → 「派生值」与「源值」可能不一致。
    """

    @QtQmlFeatures.auto_properties
    class Sample(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.count: int = 2

        @QtQmlFeatures.computed("count")
        def doubled(self) -> int:
            return self.count * 2

    obj = Sample()
    assert obj.doubled == 4
    with pytest.raises(AttributeError, match="read only"):
        obj.doubled = 99  # type: ignore[misc]
    assert obj.doubled == 4


# ------------------------------------------------- 3 computed 的 changed 不触发
def test_computed_changed_signal_does_not_fire(qt_app):
    """`xxxChanged` 存在但**不随依赖触发**，而属性值本身是正确的。

    失效含义（方向相反）：若哪天开始触发了，说明 Qt 修好了 §5.2 的陷阱，
    `subscribe()` 可以放宽到 computed，文档红线可撤。
    当前行为下：**任何 `store.someComputedChanged.connect(...)` 都永远收不到回调。**
    """

    @QtQmlFeatures.auto_properties
    class Sample(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.count: int = 0

        @QtQmlFeatures.computed("count")
        def doubled(self) -> int:
            return self.count * 2

    obj = Sample()
    hits: list[int] = []
    obj.doubledChanged.connect(lambda: hits.append(1))

    obj.count = 3
    assert obj.doubled == 6, "computed 值应随依赖刷新（读路径正常）"
    assert hits == [], (
        "computed 的 changed 信号开始触发了：请重估方案 §5.2（订阅只挂叶子的限制可放宽），"
        "并同步修改 store.subscribe 的实现与文档红线"
    )


# ------------------------------------------------------- 4 链式 computed 不失效
def _make_chain(flatten: bool) -> type[QObject]:
    class Chain(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.a: int = 1
            self.b: int = 2

        @QtQmlFeatures.computed("a", "b")
        def s(self) -> int:
            return self.a + self.b

        @QtQmlFeatures.computed("s")
        def sq(self) -> int:
            return self.s * self.s

    if flatten:
        # 关键：`_pyside_computed` 是**可变 list**，可在 auto_properties 之前就地摊平。
        Chain.sq._pyside_computed[:] = ["a", "b"]  # type: ignore[attr-defined]
    return QtQmlFeatures.auto_properties(Chain)


def test_chained_computed_goes_stale_without_flattening(qt_app):
    """computed 依赖 computed 时，改叶子后外层**静默过期**（不报错、不告警）。

    这是 NovaStore 必须自己做依赖摊平的唯一理由。失效含义：若 Qt 修好了，
    摊平逻辑可以简化（但保留也无害），本测试失败即提示重估 §5.1。
    """
    cls = _make_chain(flatten=False)
    obj = cls()
    assert obj.s == 3
    assert obj.sq == 9

    obj.a = 6
    assert obj.s == 8, "内层 computed 应正常刷新"
    assert obj.sq == 9, (
        "链式 computed 开始自动失效了：请重估方案 §5.1（摊平仍保留作防御，"
        "但可去掉「必须摊平」的硬约束与相应文档）"
    )


def test_manual_flattening_fixes_chain(qt_app):
    """摊平机制本身有效：把外层依赖改写成叶子闭包后，三层链路正确刷新。"""
    cls = _make_chain(flatten=True)
    obj = cls()
    obj.a = 6
    assert obj.s == 8
    assert obj.sq == 64, "手工摊平后链式 computed 应随叶子刷新"


# --------------------------------------------------- 5 双装饰/继承 丢字段
def test_double_decoration_drops_subclass_fields(qt_app):
    """基类与子类各自 `@auto_properties` → **子类字段丢失**（只剩基类字段）。

    失效含义：若 Qt 支持了多层注册，store 的「禁继承扩 state」可从硬约束降级为建议。
    当前行为下：NovaStore 的 store 必须**禁用继承扩字段**，用组合代替。
    """

    @QtQmlFeatures.auto_properties
    class Base(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.base_field: int = 1

    @QtQmlFeatures.auto_properties
    class Sub(Base):
        def __init__(self) -> None:
            super().__init__()
            self.sub_field: int = 2

    names = _prop_names(Sub())
    assert "base_field" in names
    assert "sub_field" not in names, (
        "继承开始保留子类字段：请重估方案 §4.1 / §3.3，store 继承限制可以放开"
    )


def test_base_undecorated_subclass_decoration_drops_base_fields(qt_app):
    """基类不装饰、子类装饰 → **基类字段丢失**（同一根因的另一个方向）。"""

    class Plain(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.base_field: int = 1

    @QtQmlFeatures.auto_properties
    class Sub(Plain):
        def __init__(self) -> None:
            super().__init__()
            self.sub_field: int = 2

    names = _prop_names(Sub())
    assert "sub_field" in names
    assert "base_field" not in names, "多层注册行为变了，请重估 store 的继承约束"


# --------------------------------------------- 6 blockSignals 冻结 QML 绑定
def test_block_signals_freezes_qml_binding(qt_app):
    """`blockSignals(True)` 期间写值：**值变了、信号被吞、QML 绑定定格**。

    这是 `patch()` 必须「屏蔽 → 写 → 解除 → 逐键补发」而不是「屏蔽后直接收尾」的原因。
    失效含义：若绑定能自动恢复，patch 可简化；当前行为下简化会造成
    「数据对了、界面不动」这类最难查的 bug。
    """
    qml = pytest.importorskip("PySide6.QtQml")

    @QtQmlFeatures.auto_properties
    class Sample(QObject):
        def __init__(self) -> None:
            super().__init__()
            self.count: int = 1

        @QtQmlFeatures.computed("count")
        def doubled(self) -> int:
            return self.count * 2

    obj = Sample()
    engine = qml.QQmlEngine()
    engine.rootContext().setContextProperty("obj", obj)
    component = qml.QQmlComponent(engine)
    component.setData(
        b"import QtQml\n"
        b"QtObject {\n"
        b"  property int plain: obj.count\n"
        b"  property int derived: obj.doubled\n"
        b"}",
        "inline.qml",
    )
    root = component.create()
    try:
        assert root is not None, component.errorString()
        assert root.property("plain") == 1
        assert root.property("derived") == 2

        obj.count = 3
        qt_app.processEvents()
        assert root.property("plain") == 3, "正常写入时普通属性绑定应刷新"
        assert root.property("derived") == 6, "正常写入时 computed 绑定应刷新"

        obj.blockSignals(True)
        obj.count = 5
        obj.blockSignals(False)
        qt_app.processEvents()
        assert obj.doubled == 10, "值本身已改变"
        assert root.property("plain") == 3, (
            "blockSignals 期间写入后普通绑定自动恢复了：请重估方案 §3.2 patch 的收尾方式"
        )
        assert root.property("derived") == 6

        # 手动补发才能让**普通属性**绑定恢复 —— patch() 正是逐键补发。
        obj.countChanged.emit()
        qt_app.processEvents()
        assert root.property("plain") == 5, "补发信号后普通绑定应恢复"
        # 但 computed 绑定仍然定格：computed 的 changed 不触发（第 3 条），
        # 补发叶子信号也救不回来。这条是「patch 后派生值不刷新」的根因，
        # 所以 NovaStore.patch 在补发叶子之后必须**再补发每个 computed 的 changed**。
        assert root.property("derived") == 6, (
            "computed 绑定靠补发叶子信号恢复了：请重估方案 §5.2 / §5.3"
        )
        assert obj.doubled == 10, "Python 侧读 computed 是最新的（缓存已失效）"

        obj.doubledChanged.emit()
        qt_app.processEvents()
        assert root.property("derived") == 10, (
            "补发 computed 的 changed 后绑定应恢复：这是 patch 收尾的第二段，"
            "缺了它 QML 侧派生值会定格（实测）"
        )
    finally:
        del root
        del component
        del engine
