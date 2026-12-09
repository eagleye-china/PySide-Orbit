# tests/test_api_freeze_version_gate.py
"""T71 版本门禁回归：冻结面按 minor 签、按 patch 发。

起因：0.3.0 发布后 ``check_all.py`` 的「版本对齐」判 ``pkg == apiVersion``，
等价于只允许 ``X.Y.0`` 发布 —— 要发 0.3.1 / 0.4.x 的 patch 必须先放宽。
本测试把放宽后的判据钉死，并反向锁住「不许改回全等」或「放宽成空校验」。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import gen_api_freeze as gz  # noqa: E402


def test_api_version_of_is_minor_zero() -> None:
    """patch 不重签清单；additive 升 minor 才换清单名。"""
    assert gz.api_version_of("0.3.0") == "0.3.0"
    assert gz.api_version_of("0.3.1") == "0.3.0"
    assert gz.api_version_of("0.3.12") == "0.3.0"
    assert gz.api_version_of("0.4.0") == "0.4.0"
    assert gz.api_version_of("1.19.7") == "1.19.0"


def test_api_minor_matches_nova_implementation() -> None:
    """与 pyside-nova/scripts/check_t45_members.py::api_minor 逐字同实现。"""
    assert gz.api_minor("0.3.7") == "0.3"
    assert gz.api_minor("0.4.0") == "0.4"
    assert gz.api_minor("1.19.0") == "1.19"


def test_patch_release_passes_gate_cross_minor_fails() -> None:
    """gate 判据 = major.minor 相等：0.3.x patch 绿、跨 minor 红。"""
    pkg, api = gz._about()  # noqa: SLF001 - 校验本仓真实版本对
    assert gz.api_minor(pkg) == gz.api_minor(api)
    assert gz.api_minor("0.3.1") == gz.api_minor(gz.api_version_of("0.3.1"))
    assert gz.api_minor("0.3.12") == gz.api_minor("0.3.0")
    assert gz.api_minor("0.4.0") != gz.api_minor("0.3.0")


def test_manifest_api_version_derived_from_package_version() -> None:
    """磁盘产物的 apiVersion 必须是 packageVersion 的 X.Y.0，且产物零漂移。"""
    man = gz.build_manifest()
    assert man["apiVersion"] == gz.api_version_of(man["packageVersion"])
    path = ROOT / "api" / f"orbit-api-{man['apiVersion']}.json"
    frozen = json.loads(path.read_text(encoding="utf-8"))
    assert frozen == man
    assert frozen["apiVersion"] == gz.api_version_of(frozen["packageVersion"])
    assert gz.api_minor(frozen["packageVersion"]) == gz.api_minor(frozen["apiVersion"])


def test_check_all_no_longer_requires_exact_equality() -> None:
    """反向锁：总门禁不得改回 ``pkg == api``，也不得把判据删成空校验。"""
    src = (ROOT / "scripts" / "check_all.py").read_text(encoding="utf-8")
    assert 'check("版本对齐（major.minor）"' in src
    assert "api_minor(pkg) == api_minor(api)" in src
    assert "pkg == api" not in src
