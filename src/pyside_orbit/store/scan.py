# src/pyside_orbit/store/scan.py
"""store 用法的静态扫描（CI 阻断项）。

三条规则，都是「文档写了但代码不听」的高频翻车点：

===============  ==========================================================
规则              拦截内容
===============  ==========================================================
``pinia-name``   源码出现 ``$patch`` / ``$reset`` 等 Pinia 原名（Python 语法不合法）
``computed-sub`` ``xxxChanged.connect(...)`` 的目标是 ``@computed``（永远不触发）
``qtqml-direct`` ``stores/`` 目录直接 import ``QtQmlFeatures``（业务层不该感知 Qt 模块）
===============  ==========================================================

用法::

    from pyside_orbit.store.scan import scan_paths
    issues = scan_paths([Path("src"), Path("app/stores")])
    if issues:
        raise SystemExit("\\n".join(str(i) for i in issues))

行内豁免：注释 ``# pinia-name-ok``（仅在确有需要写文档字符串示例时使用）。
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

PINIA_NAMES = ("$patch", "$reset", "$subscribe", "$onAction", "$dispose", "$state")

_COMPUTED_DEF = re.compile(r"^\s*@computed\(")
_DEF = re.compile(r"^\s*def\s+(\w+)\s*\(")
_CONNECT = re.compile(r"\.(\w+)Changed\.connect\(")
_QTQML_DIRECT = re.compile(r"(from\s+PySide6\.QtQmlFeatures\s+import|import\s+PySide6\.QtQmlFeatures)")
_EXEMPT = "pinia-name-ok"


@dataclass(frozen=True)
class Issue:
    path: str
    line: int
    rule: str
    message: str

    def __str__(self) -> str:
        return f"{self.path}:{self.line}: [{self.rule}] {self.message}"


def scan_text(text: str, filename: str = "<string>", *, in_stores_dir: bool = False) -> list[Issue]:
    issues: list[Issue] = []
    lines = text.splitlines()

    # 第一遍：收集本文件定义的全部 computed 名（顺序无关，避免「connect 写在定义前」漏判）
    computed_names: set[str] = set()
    pending = False
    for raw in lines:
        if _COMPUTED_DEF.match(raw):
            pending = True
            continue
        if pending:
            match = _DEF.match(raw)
            if match:
                computed_names.add(match.group(1))
                pending = False

    # 第二遍：逐行判三条规则
    for lineno, line in enumerate(lines, start=1):
        if _EXEMPT not in line:
            for name in PINIA_NAMES:
                if name in line:
                    issues.append(
                        Issue(filename, lineno, "pinia-name", f"Pinia 原名 {name} 在 Python 中不可用")
                    )
                    break

        for target in _CONNECT.findall(line):
            if target in computed_names:
                issues.append(
                    Issue(
                        filename,
                        lineno,
                        "computed-sub",
                        f"订阅了 computed {target}Changed：该信号不随依赖触发，永远收不到回调",
                    )
                )

        if in_stores_dir and _QTQML_DIRECT.search(line):
            issues.append(
                Issue(
                    filename,
                    lineno,
                    "qtqml-direct",
                    "业务 stores/ 不应直接 import QtQmlFeatures（由 pyside_orbit.store 封装）",
                )
            )
    return issues


def scan_paths(paths: Iterable[Path | str], *, suffixes: tuple[str, ...] = (".py",)) -> list[Issue]:
    issues: list[Issue] = []
    for root in paths:
        root_path = Path(root)
        files = [root_path] if root_path.is_file() else sorted(root_path.rglob("*"))
        for path in files:
            if not path.is_file() or path.suffix not in suffixes:
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue
            issues.extend(
                scan_text(
                    text,
                    str(path),
                    in_stores_dir="stores" in path.parts,
                )
            )
    return issues


def main(argv: list[str] | None = None) -> int:
    import sys

    args = list(sys.argv[1:] if argv is None else argv) or ["src"]
    issues = scan_paths(args)
    for issue in issues:
        print(issue)
    return 1 if issues else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
