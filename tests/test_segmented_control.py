# tests/test_segmented_control.py
# 0.3.0（2026-12-09）：NovaSegmented「三象」分段选择器的静态契约
"""NovaSegmented 契约层验收（不启动 QML 引擎，纯文本断言）。

为什么测这些：本轮实现时踩过两处只有截图才看得见的坑，这里固化为回归判据 ——
1. 选项契约字段是 ``value``（宿主若写 ``code``，三段全不命中、滑块整条不显示）；
2. ``options`` 必须对 Python ``QVariantList`` 兜底（坑位 70：``Array.isArray`` 恒 false）。

a11y 的五项结构判据由 ``scripts/check_a11y.py`` 负责（本文件只补「单一语义」这一条）。
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
QML_ROOT = ROOT / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit"
QML = QML_ROOT / "Controls" / "NovaSegmented.qml"


def _text() -> str:
    return QML.read_text(encoding="utf-8")


def test_registered_in_qmldir() -> None:
    lines = [ln.strip() for ln in (QML_ROOT / "qmldir").read_text(encoding="utf-8").splitlines()]
    assert "NovaSegmented 1.0 Controls/NovaSegmented.qml" in lines
    assert QML.is_file()


def test_option_contract_reads_value_not_code() -> None:
    """契约字段是 label / value / icon / disable —— 宿主写 code 会静默失效。"""
    text = _text()
    assert "value: o.value" in text
    assert "label: String(o.label" in text
    # 归一化不得依赖 code 字段（本轮实测坑）
    assert "o.code" not in text


def test_qvariantlist_tolerated() -> None:
    """坑位 70 库侧兜底：QVariantList 的 Array.isArray 恒 false，须按 length 逐项取。"""
    text = _text()
    assert "Array.isArray(src)" in text
    assert 'typeof src.length === "number"' in text


def test_single_a11y_semantics() -> None:
    """根节点是唯一上报节点（RadioButton），子按钮一律 ignored。"""
    text = _text()
    assert "Accessible.role: Accessible.RadioButton" in text
    assert "Accessible.ignored: true" in text
    assert "activeFocusOnTab: false" in text   # 焦点归根，Tab 不逐段停留
    assert "NovaFocusRing" in text


def test_keyboard_three_way() -> None:
    text = _text()
    for key in ("Keys.onLeftPressed", "Keys.onRightPressed", "Keys.onSpacePressed"):
        assert key in text, key
    assert "function _step(" in text


def test_thumb_follows_index() -> None:
    """滑块位置必须由选中索引驱动（而不是两态判断）。"""
    text = _text()
    assert "x: root._inset + root._index * root._segW" in text
    assert "_index" in text and "_segW" in text
