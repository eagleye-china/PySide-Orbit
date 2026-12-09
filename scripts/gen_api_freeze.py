#!/usr/bin/env python3
# scripts/gen_api_freeze.py
"""生成 pyside-orbit API 冻结清单：qmldir 导出 = 公共 API 面，逐类型快照公共成员签名。

口径对齐 pyside-nova/scripts/gen_api_freeze.py：
- `_` 前缀私有成员不进冻结面
- 指纹 = canonical JSON sha256 前 16 位
- 产物 api/orbit-api-<apiVersion>.json（生成器产物禁手改）
- T71 起冻结面「按 minor 签、按 patch 发」：apiVersion = MAJOR.MINOR.0，
  gate 判 major.minor 相等；版本拆解的唯一派生点是本文件的 api_version_of()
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


def _strip_comments(text: str) -> str:
    """逐行剥注释，**保留行数与缩进**。

    不用 ``re.sub(r"/\\*.*?\\*/", "", text, re.S)``：那会把跨行块注释两侧的内容
    拼成一行，拼出来的行首缩进是假的 —— 一旦拼出 0 缩进行，最小缩进被拉到 0，
    整个文件的成员都会被「缩进定层」滤掉（静默产出 props=[]）。
    字符串里的 ``//``（如 ``"https://…"``）会误剥该行剩余文本，但声明在它之前
    已捕获，且缩进不受影响。
    """
    out: list[str] = []
    in_block = False
    for line in text.splitlines():
        buf: list[str] = []
        i = 0
        while i < len(line):
            if in_block:
                end = line.find("*/", i)
                if end < 0:
                    break
                in_block = False
                i = end + 2
                continue
            block = line.find("/*", i)
            slash = line.find("//", i)
            if slash >= 0 and (block < 0 or slash < block):
                buf.append(line[i:slash])
                break
            if block >= 0:
                buf.append(line[i:block])
                in_block = True
                i = block + 2
                continue
            buf.append(line[i:])
            break
        out.append("".join(buf))
    return "\n".join(out)


def api_version_of(version: str) -> str:
    """包版本 → API 冻结面版本（``MAJOR.MINOR.0``）。

    T71 起冻结面「按 minor 签、按 patch 发」：patch 发布（如 ``0.3.1``）不重签
    清单，清单名与 ``apiVersion`` 仍为 ``0.3.0``，``packageVersion`` 记真实包版本。
    门禁判据相应从「包版本 == apiVersion」放宽为「major.minor 相等」。

    与 ``pyside-nova/scripts/gen_api_freeze.py::api_version_of`` 同实现 ——
    跨库口径的唯一派生点，不要在别处另写一份版本拆解。
    """
    m = re.match(r"(\d+)\.(\d+)\.(\d+)", version)
    if m is None:
        raise SystemExit(f"版本号无法解析：{version!r}")
    return f"{m.group(1)}.{m.group(2)}.0"


def api_minor(version: str) -> str:
    """``X.Y.Z`` → ``X.Y``：冻结面按 minor 签、patch 发布不重签（T71）。

    与 ``pyside-nova/scripts/check_t45_members.py::api_minor`` 同实现。
    """
    return ".".join(version.split(".")[:2])


def _about() -> tuple[str, str]:
    """返回 (packageVersion, apiVersion)；API 面用 MAJOR.MINOR.0。"""
    text = (ROOT / "src" / "pyside_orbit" / "__about__.py").read_text(encoding="utf-8")
    ver = re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)
    return ver, api_version_of(ver)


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


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def members(text: str) -> dict:
    """取组件**根层**公开成员。

    缩进定层（T67 修正）：QML 里 ``delegate: Item { readonly property bool on: ... }``
    这类委托/内部作用域声明，从行级看与组件根属性同形。T58 放宽 PROP_RE 后，
    委托内成员一并进了冻结面 —— NovaSegmented 多出 ``ro on:bool``，NovaDataGrid
    多出 19 项委托属性（含重复）与 8 个 ``onXxxChanged()`` 回调名。规则与
    ``nova-idd/astscan.surface_qml`` 同口径：**只有缩进等于本文件成员最小缩进
    的行，才算组件级成员**；委托永远比根深一层。注释先剥掉，免得被注释掉的
    旧声明参与定层。
    """
    text = _strip_comments(text)
    hits: list[tuple[int, str, str]] = []
    for ln in text.splitlines():
        m = PROP_RE.match(ln)
        if m and is_public(m.group(3)):
            ro = "ro " if m.group(1) else ""
            hits.append((_indent(ln), "props", f"{ro}{m.group(3)}:{m.group(2)}"))
            continue
        m = SIGNAL_RE.match(ln)
        if m and is_public(m.group(1)):
            hits.append((_indent(ln), "signals", f"{m.group(1)}({m.group(2).strip()})"))
            continue
        m = FUNC_RE.match(ln)
        if m and is_public(m.group(1)):
            hits.append((_indent(ln), "methods", f"{m.group(1)}({m.group(2).strip()})"))
    if not hits:
        return {"props": [], "signals": [], "methods": []}
    top = min(indent for indent, _, _ in hits)
    out: dict[str, list[str]] = {"props": [], "signals": [], "methods": []}
    for indent, kind, token in hits:
        if indent == top:
            out[kind].append(token)
    return {kind: sorted(set(tokens)) for kind, tokens in out.items()}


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
