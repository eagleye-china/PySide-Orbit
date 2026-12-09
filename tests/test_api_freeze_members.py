# tests/test_api_freeze_members.py
"""冻结面成员提取回归：**委托作用域不得混进组件公开面**。

起因（T67）：``gen_api_freeze.members()`` 原来是纯行级正则，不问缩进层级。
``NovaSegmented.qml`` 里 ``delegate: Item { readonly property bool on: ... }``
的 ``on`` 被记成组件公开属性（``ro on:bool``）；``NovaDataGrid.qml`` 更脏 ——
19 项委托属性（``ro colDef:var`` 重复出现 4 次）与 8 个 ``onXxxChanged()``
回调名一并进面。

冻结面是「对外承诺了什么」的事实地基：脏一条就等于承诺了一个不存在的 API，
下游（nova-idd 的 L2 契约快照、跨库比对）会照着这个假面去对齐。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_api_freeze as gz  # noqa: E402

QML_ROOT = ROOT / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit"


DELEGATE_QML = """\
Item {
    id: root
    property string title: "x"
    readonly property bool dark: false
    signal activated(string key, int index)

    Row {
        Repeater {
            delegate: Item {
                required property int index
                readonly property bool on: index % 2
                property int slotData: 0
                function onRowsChanged() { return 1 }
            }
        }
    }
}
"""


def test_delegate_members_are_excluded() -> None:
    m = gz.members(DELEGATE_QML)
    assert m["props"] == ["ro dark:bool", "title:string"]
    assert "ro on:bool" not in m["props"]
    assert not any(p.startswith("slotData") for p in m["props"])
    assert m["signals"] == ["activated(string key, int index)"]
    assert m["methods"] == []


def test_delegate_before_root_members_does_not_shift_the_top() -> None:
    """委托块出现在根属性**之前**时，定层不能被它带偏（顺序无关）。"""
    qml = """\
Item {
    Column {
        delegate: Item {
            readonly property bool on: true
        }
    }

    property int after: 1
}
"""
    assert gz.members(qml)["props"] == ["after:int"]


def test_commented_declaration_is_ignored() -> None:
    """注释掉的顶层声明不参与定层，也不产出 token。"""
    qml = """\
Item {
    //  property bool ghost: true
    /*  property bool ghost2: false  */
    property int real: 1
}
"""
    assert gz.members(qml)["props"] == ["real:int"]


def test_multiline_block_comment_hides_fake_members() -> None:
    """注释里的伪代码不是公开面（跨行块注释同样要剥净）。"""
    qml = """\
Item {
    /*
    property bool ghost: true
    delegate: Item { property int ghost2: 0 }
    */
    property int keep: 1
}
"""
    assert gz.members(qml)["props"] == ["keep:int"]


def test_duplicate_delegate_declarations_are_deduped() -> None:
    """两个委托声明同名属性 —— 旧实现在冻结面里会产出重复条目。"""
    qml = """\
Item {
    property int keep: 1
    Column {
        delegate: Item { property int slotData: 0 }
    }
    Column {
        delegate: Item { property int slotData: 0 }
    }
}
"""
    m = gz.members(qml)
    assert m["props"] == ["keep:int"]
    assert len(m["props"]) == len(set(m["props"]))


def test_real_segmented_freeze_has_no_delegate_pollution() -> None:
    """真文件：NovaSegmented 的公开面里没有委托的 on / index / modelData。"""
    src = (QML_ROOT / "Controls" / "NovaSegmented.qml").read_text(encoding="utf-8")
    m = gz.members(src)
    assert "ro on:bool" not in m["props"]
    assert not any(p.endswith(":int") and p.split(":")[0] in {"ro index", "ro columnIndex"} for p in m["props"])
    assert not any(p.startswith("ro slotData") for p in m["props"])


def test_frozen_artifact_is_deduped_and_root_only() -> None:
    """产物级：每个类型的成员表无重复，且能对回源文件的根层声明。"""
    man = json.loads((ROOT / "api" / "orbit-api-0.3.0.json").read_text(encoding="utf-8"))
    assert man["counts"]["total"] == len(man["types"])
    for name, info in man["types"].items():
        for kind in ("props", "signals", "methods"):
            assert len(info[kind]) == len(set(info[kind])), f"{name} {kind} 有重复"
        src = QML_ROOT / info["file"].split("Nova/Orbit/", 1)[-1]
        live = gz.members(src.read_text(encoding="utf-8"))
        assert live["props"] == info["props"], f"{name} props 与源不一致"
