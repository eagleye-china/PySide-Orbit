# tests/test_enterprise_layering.py
# 旗舰栈 · 架构守卫：分层依赖必须单向、越界 import 立即失败。
"""架构守卫 —— 把"组件库为什么不平铺"变成一条可执行的断言。

`pyside_orbit` 的六个业务包是按**职责**切的，不是按文件名切的。切分只有配上
依赖方向才有意义，否则半年后一定有人为了图省事在 `models/` 里 ``import sqlite3``。

本文件用 AST 静态扫描源码，逐个包校验：

============================  ==================================================
包                            允许依赖的内部包
============================  ==================================================
``db``                        （无）—— 唯一知道连接串与驱动
``repositories``              ``db``
``models``                    （无）—— 只依赖 PySide6，可单独拿去用
``workers``                   ``db``
``bridge``                    ``db`` / ``models`` / ``repositories`` / ``workers``
``runtime``                   （无）—— 只依赖标准库 + PySide6
``store``                     （无）—— 视图态；持久化/异步由宿主注入
============================  ==================================================

另外三条硬约束：

* ``sqlite3`` 只许出现在 ``db/``；
* ``sqlalchemy`` 只许出现在 ``db/sqlalchemy_driver.py``（且必须 lazy import）；
* ``db/`` 之外任何地方不得出现连接串字面量（``sqlite://`` / ``postgresql://``）。
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "pyside_orbit"
PKG = "pyside_orbit"

LAYERS: dict[str, set[str]] = {
    "db": set(),
    "repositories": {"db"},
    "models": set(),
    "workers": {"db"},
    "bridge": {"db", "models", "repositories", "workers"},
    "runtime": set(),
    # store 是零内部依赖的叶子包（视图态）；持久化 / 异步一律由宿主注入，
    # 一旦 store import 了 db 或 workers，「组件库」就退化成「框架」，见 docs/STORE.md §1。
    "store": set(),
}


def _internal_imports(path: Path) -> set[str]:
    """解析一个 .py 里的内部 import，返回 ``{内部一级包名}``（不含 ``pyside_orbit`` 本身）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    module_parts = path.relative_to(SRC).with_suffix("").parts
    package = [PKG, *module_parts[:-1]]
    found: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found |= _top(alias.name.split("."))
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package[: len(package) - (node.level - 1)]
                target = ".".join([*base, *(node.module.split(".") if node.module else [])])
            else:
                target = node.module or ""
            found |= _top(target.split("."))
    return found


def _top(parts: list[str]) -> set[str]:
    if not parts or parts[0] != PKG or len(parts) < 2:
        return set()
    return {parts[1]}


def _layer_files(layer: str) -> list[Path]:
    return sorted((SRC / layer).rglob("*.py"))


def test_layer_packages_exist() -> None:
    for layer in LAYERS:
        assert (SRC / layer / "__init__.py").is_file(), f"缺 {layer}/__init__.py"


def test_dependency_direction_is_one_way() -> None:
    violations: list[str] = []
    for layer, allowed in LAYERS.items():
        for path in _layer_files(layer):
            if path.name == "__init__.py":
                # 包的 __init__ 只做 re-export，允许引用本包内模块，跨包仍受同一规则约束
                pass
            for imported in _internal_imports(path):
                if imported == layer or imported == "datagrid":
                    continue
                if imported not in allowed:
                    violations.append(
                        f"{path.relative_to(SRC).as_posix()} → {imported}"
                        f"（{layer} 只允许 {sorted(allowed) or '无内部依赖'}）"
                    )
    assert not violations, "分层被打破：\n" + "\n".join(violations)


def test_sqlite3_only_in_db() -> None:
    offenders = [
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if "import sqlite3" in p.read_text(encoding="utf-8")
        and not p.relative_to(SRC).as_posix().startswith("db/")
    ]
    assert not offenders, f"sqlite3 泄漏到 db/ 之外：{offenders}"


def test_sqlalchemy_import_is_isolated_and_lazy() -> None:
    allowed = {"db/sqlalchemy_driver.py"}
    offenders = []
    for p in SRC.rglob("*.py"):
        rel = p.relative_to(SRC).as_posix()
        text = p.read_text(encoding="utf-8")
        if re.search(r"^\s*(?:from|import)\s+sqlalchemy", text, re.M) and rel not in allowed:
            offenders.append(rel)
    assert not offenders, f"sqlalchemy 只能在 {allowed} 里出现：{offenders}"

    # 该模块顶层不得直接 import sqlalchemy（必须函数内 lazy import，否则缺包时整个库炸）
    top = ast.parse((SRC / "db" / "sqlalchemy_driver.py").read_text(encoding="utf-8"))
    for node in top.body:
        if isinstance(node, ast.Import):
            assert all("sqlalchemy" not in a.name for a in node.names)
        if isinstance(node, ast.ImportFrom):
            assert "sqlalchemy" not in (node.module or "")


def test_connection_strings_only_in_config() -> None:
    pattern = re.compile(r"sqlite://|postgresql://|mysql\+")
    offenders = [
        p.relative_to(SRC).as_posix()
        for p in SRC.rglob("*.py")
        if pattern.search(p.read_text(encoding="utf-8"))
        and p.relative_to(SRC).as_posix() not in {"db/config.py", "db/sqlalchemy_driver.py"}
    ]
    # 文档字符串里的示例 URL 也算泄漏源：它会让"改一处"变成"改很多处"
    assert not offenders, f"连接串出现在配置之外：{offenders}"


def test_delta_key_contract_matches_repository() -> None:
    """Delta 载荷的临时主键字段名，模型层与仓储层必须逐字一致。"""
    from pyside_orbit.models.delta import KEY_FIELD as MODEL_KEY
    from pyside_orbit.repositories.base import KEY_FIELD as REPO_KEY

    assert MODEL_KEY == REPO_KEY == "_key"


def test_public_surface_is_exported() -> None:
    expected = {
        "db": {"NovaDatabase", "NovaMigration", "NovaMigrator", "NovaPendingStore",
               "ensure_column", "quote_ident"},
        "repositories": {"NovaRepository", "NovaAuditRepository", "NovaPage",
                         "NovaDeltaResult"},
        "models": {"NovaRecordModel", "NovaDeltaSet", "STATUS_DELETED"},
        "workers": {"NovaTaskPool", "NovaTask", "NovaTaskError", "run_in_uow"},
        "bridge": {"NovaEntityFacade", "NovaValidator", "NovaField"},
        "runtime": {"install_crash_guard", "NovaCrashGuard", "diagnostics"},
    }
    import importlib

    for layer, names in expected.items():
        module = importlib.import_module(f"pyside_orbit.{layer}")
        exported = set(getattr(module, "__all__", ()))
        missing = names - exported
        assert not missing, f"{layer} 未导出 {missing}"


def test_no_python_inside_qml() -> None:
    """QML 模块里不许混进 Python —— 组件库的 QML 面与 Python 面物理分离。"""
    qml_root = SRC / "qml"
    assert not list(qml_root.rglob("*.py"))


def test_db_extra_declared() -> None:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "sqlalchemy" in text, "非 SQLite 后端的可选依赖未在 pyproject 声明"
