#!/usr/bin/env python3
# scripts/gen_api_freeze.py
"""生成 pyside-orbit API 冻结清单：qmldir 导出 = 公共 API 面，逐类型快照公共成员签名。

口径对齐 pyside-nova/scripts/gen_api_freeze.py：
- `_` 前缀私有成员不进冻结面
- 指纹 = canonical JSON sha256 前 16 位
- 产物 api/orbit-api-<apiVersion>.json（生成器产物禁手改）
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent
QML_ROOT = ROOT / "src" / "pyside_orbit" / "qml" / "Nova"
OUT_JSON = ROOT / "api"
SCHEMA = "orbit-api-freeze/1"
BASELINE = "pyside-nova 提升库"
MODULE_DIR = "Orbit"
MODULE_URI = "Nova.Orbit"

# T58 校准（2026-12-09）：原正则要求 `property <a> <b> <c>:` 三段，导致
# `property var x: 1` / `property alias s: _s.data` 一律不匹配 —— 13 个组合壳的
# props 全部记成 0，冻结面「有清单无属性」。改为与 pyside-nova gen_apidocs.parse_qml
# 同口径（可选 readonly + 类型/alias 两段），口径统一后才谈得上跨库比对。
PROP_RE = re.compile(r"^\s*(readonly\s+)?property\s+([\w<>]+)\s+(\w+)\s*(.*)$")
SIGNAL_RE = re.compile(r"^\s*signal\s+(\w+)\s*\(([^)]*)\)")
FUNC_RE = re.compile(r"^\s*function\s+(\w+)\s*\(([^)]*)\)")


def _about() -> tuple[str, str]:
    text = (ROOT / "src" / "pyside_orbit" / "__about__.py").read_text(encoding="utf-8")
    ver = re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", ver)
    return ver, f"{m.group(1)}.{m.group(2)}.0"


def is_public(name: str) -> bool:
    return not name.startswith("_")


def read_qmldir(path: Path) -> list[dict]:
    out = []
    for ln in path.read_text(encoding="utf-8").splitlines():
        ln = ln.strip()
        parts = ln.split()
        if len(parts) >= 3 and parts[1].startswith("1.") and not ln.startswith("#"):
            out.append({"name": parts[0], "file": parts[2]})
    return out


def members(text: str) -> dict:
    props, signals, methods = [], [], []
    for ln in text.splitlines():
        m = PROP_RE.match(ln)
        if m and not ln.strip().startswith("//"):
            readonly = m.group(1) is not None
            name = m.group(3)
            typ = m.group(2)
            if is_public(name):
                props.append(f"{'ro ' if readonly else ''}{name}:{typ}")
            continue
        m = SIGNAL_RE.match(ln)
        if m and is_public(m.group(1)):
            signals.append(f"{m.group(1)}({m.group(2).strip()})")
            continue
        m = FUNC_RE.match(ln)
        if m and is_public(m.group(1)):
            methods.append(f"{m.group(1)}({m.group(2).strip()})")
    return {"props": sorted(props), "signals": sorted(signals), "methods": sorted(methods)}


def collect() -> tuple[dict, list[str]]:
    from check_a11y import ORBIT
    qmldir = QML_ROOT / MODULE_DIR / "qmldir"
    types: dict[str, dict] = {}
    errors: list[str] = []
    for t in read_qmldir(qmldir):
        src = qmldir.parent / t["file"]
        if not src.exists():
            errors.append(f"{t['name']} 物理文件缺失：{t['file']}")
            continue
        cls = ORBIT.get(t["name"])
        types[f"{MODULE_URI}.{t['name']}"] = {
            "module": MODULE_URI,
            "file": f"Nova/{MODULE_DIR}/{t['file']}",
            "kind": "component",
            "a11y": cls[0] if cls else "unregistered",
            **members(src.read_text(encoding="utf-8")),
        }
    return {"module": MODULE_URI, "types": dict(sorted(types.items()))}, errors


def fingerprint(surface: dict) -> str:
    canon = json.dumps(surface, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()[:16]


def build_manifest() -> dict:
    pkg, api = _about()
    surface, errors = collect()
    if errors:
        raise SystemExit("冻结面收集失败：\n  " + "\n  ".join(errors))
    return {
        "schema": SCHEMA, "package": "pyside-orbit",
        "apiVersion": api, "packageVersion": pkg, "baseline": BASELINE,
        "counts": {"total": len(surface["types"]), "modules": {MODULE_URI: len(surface["types"])}},
        "modules": {MODULE_URI: {"module": MODULE_URI, "version": "1.0",
                                  "types": sorted(k.split(".")[-1] for k in surface["types"]),
                                  "singletons": []}},
        "types": surface["types"], "fingerprint": fingerprint(surface),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="只校验产物与当前源一致")
    args = ap.parse_args()
    man = build_manifest()
    path = OUT_JSON / f"orbit-api-{man['apiVersion']}.json"
    if args.check:
        if not path.exists():
            print(f"FAIL 产物缺失：{path}")
            return 1
        old = json.loads(path.read_text(encoding="utf-8"))
        ok = old == man
        print(f"{'PASS' if ok else 'FAIL'} 冻结面一致：{path.name} 指纹={man['fingerprint']} 类型={man['counts']['total']}")
        return 0 if ok else 1
    OUT_JSON.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"生成 {path.name}：指纹={man['fingerprint']} 类型={man['counts']['total']}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(SCRIPT_DIR))
    sys.exit(main())
