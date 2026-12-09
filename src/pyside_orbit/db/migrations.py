# src/pyside_orbit/db/migrations.py
# 数据层第 4 件：版本化迁移（零第三方依赖，替代 Alembic 的常用 20%）。
"""``NovaMigrator`` —— 启动即迁移，幂等、可审计、失败不留半截。

## 为什么不用 Alembic

Alembic 是成熟方案，但对"装配式组件库"有三个硬伤，因此本库自带迁移器：

1. **它不是零依赖的。** Alembic 会带进 Mako + MarkupSafe + 一串传递依赖，
   而这份组件库对宿主的承诺是"装 PySide6 即可用"；为了加一张表就让宿主
   多背 5 个包，与库的定位冲突。需要 Alembic 的团队仍可用它迁移同一批表 ——
   本迁移器只写标准 SQL，不锁死任何东西。
2. **它的首次接入要手改文件。** ``alembic init`` 生成 ``env.py`` 后必须手写
   ``config.attributes['connection']`` 注入、``render_as_batch=True``、URL 脱钩，
   三处任一漏改就是运行期报错。本库的接入是**一个列表 + 一行调用**。
3. **它的版本模型以"脚本文件"为单位。** 装配式库的迁移天然是代码内的数据
   （随包发布），不需要目录扫描、不需要 ``script_location``。

## 语义保证

* **版本单调**：迁移按 ``version`` 升序执行；重复 / 乱序在构造时即报错，不等到运行期。
* **原子**：一个版本 = 一个事务。语句报错 → 整版回滚且**不记账**，库仍停在上一个
  已记账版本，可修好再跑。
* **幂等**：已记账版本永不重跑；``ensure_column`` 让"加列"这类最常见的演进
  可以放心重复声明。
* **可审计**：``orbit_schema_version`` 记录 version / name / applied_at / 耗时，
  ``history()`` 直接出迁移履历。

## 关于 downgrade

提供但**不推荐**：SQLite 删列、改类型都可能导致不可逆的数据丢失，生产回滚的
正确姿势是"备份 + 前向补偿迁移"。``downgrade()`` 要求显式 ``force=True``，
且没有 ``down`` 声明的版本会直接拒绝 —— 不给"以为能回滚其实丢数据"留空间。
"""
from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .database import NovaDatabase, NovaUnitOfWork
from .errors import NovaDbError, NovaMigrationError

log = logging.getLogger("pyside_orbit.db.migrations")

VERSION_TABLE = "orbit_schema_version"

VERSION_DDL = f"""
CREATE TABLE IF NOT EXISTS {VERSION_TABLE} (
    version    INTEGER PRIMARY KEY,
    name       TEXT    NOT NULL,
    applied_at TEXT    NOT NULL,
    duration_ms INTEGER NOT NULL DEFAULT 0
)
"""


@dataclass(frozen=True)
class NovaMigration:
    """一个迁移版本。

    Args:
        version: 正整数，全局唯一且单调递增。
        name: 人类可读的变更标题（会记进版本表）。
        statements: 直接执行的 SQL 语句（按顺序）。
        up: 需要 Python 逻辑时使用（与 ``statements`` 可同时给，先语句后回调）。
        down: 可选回滚语句；不提供则该版本不可自动回滚。
    """

    version: int
    name: str
    statements: Sequence[str] = field(default_factory=tuple)
    up: Callable[[NovaUnitOfWork], None] | None = None
    down: Sequence[str] = field(default_factory=tuple)

    def __post_init__(self) -> None:
        if not isinstance(self.version, int) or self.version < 1:
            raise NovaMigrationError(f"version 必须是 >=1 的整数：{self.version!r}")
        if not self.name.strip():
            raise NovaMigrationError(f"version {self.version} 缺少 name")


def _validate(migrations: Sequence[NovaMigration]) -> list[NovaMigration]:
    ordered = sorted(migrations, key=lambda m: m.version)
    seen: set[int] = set()
    for m in ordered:
        if m.version in seen:
            raise NovaMigrationError(f"重复的迁移版本：{m.version}")
        seen.add(m.version)
    return ordered


class NovaMigrator:
    """把库推进到目标版本。

    ::

        MIGRATIONS = [
            NovaMigration(1, "建任务表", statements=["CREATE TABLE task (...)" ]),
            NovaMigration(2, "加优先级列", up=lambda uow: ensure_column(uow, "task", "prio",
                                                                    "INTEGER NOT NULL DEFAULT 0")),
        ]
        db.migrate(MIGRATIONS)      # 幂等：已应用的版本跳过
    """

    def __init__(self, database: NovaDatabase, migrations: Sequence[NovaMigration] = ()) -> None:
        self.db = database
        self.migrations = _validate(migrations)

    # ── 版本账 ───────────────────────────────────────────────────
    def ensure_table(self) -> None:
        self.db.execute(VERSION_DDL)

    def current(self) -> int:
        if not self.db.table_exists(VERSION_TABLE):
            return 0
        value = self.db.scalar(f"SELECT MAX(version) FROM {VERSION_TABLE}", default=0)
        return int(value or 0)

    def pending(self) -> list[NovaMigration]:
        now = self.current()
        return [m for m in self.migrations if m.version > now]

    def history(self) -> list[dict[str, Any]]:
        if not self.db.table_exists(VERSION_TABLE):
            return []
        return self.db.query(
            f"SELECT version, name, applied_at, duration_ms FROM {VERSION_TABLE} ORDER BY version"
        )

    # ── 执行 ─────────────────────────────────────────────────────
    def upgrade(self, target: int | None = None) -> list[int]:
        """应用所有未记账版本（或推进到 ``target``）；返回本次应用的版本列表。"""
        self.ensure_table()
        todo = [m for m in self.pending() if target is None or m.version <= target]
        applied: list[int] = []
        for migration in todo:
            started = time.perf_counter()
            try:
                with self.db.unit_of_work(name=f"migrate-{migration.version}") as uow:
                    for sql in migration.statements:
                        uow.execute(sql)
                    if migration.up is not None:
                        migration.up(uow)
                    elapsed = int((time.perf_counter() - started) * 1000)
                    uow.execute(
                        f"INSERT INTO {VERSION_TABLE}(version, name, applied_at, duration_ms)"
                        " VALUES (?, ?, ?, ?)",
                        (migration.version, migration.name, _now(), elapsed),
                    )
            except NovaDbError as exc:
                raise NovaMigrationError(
                    f"迁移 v{migration.version}「{migration.name}」失败并已回滚：{exc}"
                ) from exc
            except Exception as exc:  # noqa: BLE001 - up 回调是宿主代码，统一转迁移异常
                raise NovaMigrationError(
                    f"迁移 v{migration.version}「{migration.name}」回调失败并已回滚：{exc}"
                ) from exc
            applied.append(migration.version)
            log.info("迁移 v%s「%s」已应用", migration.version, migration.name)
        return applied

    def downgrade(self, target: int = 0, *, force: bool = False) -> list[int]:
        """回滚到 ``target``（默认清空）。**危险**：需显式 ``force=True``。"""
        if not force:
            raise NovaMigrationError(
                "downgrade 会丢数据；如确需回滚请传 force=True，并先做备份"
            )
        self.ensure_table()
        done = [m for m in reversed(self.migrations) if self.current() >= m.version > target]
        reverted: list[int] = []
        for migration in done:
            if not migration.down:
                raise NovaMigrationError(f"v{migration.version} 未声明 down，拒绝回滚")
            with self.db.unit_of_work(name=f"revert-{migration.version}") as uow:
                for sql in migration.down:
                    uow.execute(sql)
                uow.execute(f"DELETE FROM {VERSION_TABLE} WHERE version=?", (migration.version,))
            reverted.append(migration.version)
        return reverted

    def plan(self) -> str:
        """人类可读的迁移计划（CLI / 诊断面板用）。"""
        now = self.current()
        lines = [f"当前版本 v{now}，共 {len(self.migrations)} 个迁移"]
        for m in self.migrations:
            mark = "已应用" if m.version <= now else "待应用"
            lines.append(f"  [{mark}] v{m.version} {m.name}")
        return "\n".join(lines)


# ── 迁移辅助：把"最常见的演进"变成一行 ───────────────────────────────
def ensure_column(uow: NovaUnitOfWork, table: str, column: str, ddl: str) -> bool:
    """表上没这一列就加上；已有则跳过。返回是否真的加了列。

    ``ALTER TABLE ADD COLUMN`` 是 SQLite 少数几件不需要重建表的结构变更，
    因此加列可以放心写进迁移而不必担心数据搬迁。
    """
    db = uow.database
    existing = db.columns_of(table)
    if column in existing:
        return False
    uow.execute(f"ALTER TABLE {db.quote(table)} ADD COLUMN {db.quote(column)} {ddl}")
    return True


def ensure_index(uow: NovaUnitOfWork, table: str, columns: Sequence[str],
                 *, unique: bool = False, name: str = "") -> None:
    """建索引（``IF NOT EXISTS``，可重复声明）。"""
    db = uow.database
    idx = name or f"ix_{table}_{'_'.join(columns)}"
    cols = ", ".join(db.quote(c) for c in columns)
    uow.execute(
        f"CREATE {'UNIQUE ' if unique else ''}INDEX IF NOT EXISTS {db.quote(idx)}"
        f" ON {db.quote(table)} ({cols})"
    )


def rebuild_table(uow: NovaUnitOfWork, table: str, create_sql: str,
                  columns: Sequence[str]) -> None:
    """SQLite 的 batch 模式：建新表 → 拷数据 → 换名。

    删列、改列类型、改约束在 SQLite 上只能靠"重建表"完成（``DROP COLUMN`` 虽
    自 3.35 起可用，但对带索引/约束的列仍会失败）。

    ``create_sql`` 用 ``{table}`` 占位表名，例如::

        rebuild_table(uow, "task",
                      'CREATE TABLE {table} (id INTEGER PRIMARY KEY, title TEXT NOT NULL)',
                      ["id", "title"])

    占位用字面替换而非 ``str.format``：DDL 里常有 ``CHECK(json_valid(x))`` 之类
    的花括号，format 会把它们当占位符直接报错。
    """
    db = uow.database
    tmp = f"{table}_orbit_new"
    cols = ", ".join(db.quote(c) for c in columns)
    uow.execute(f"DROP TABLE IF EXISTS {db.quote(tmp)}")
    uow.execute(create_sql.replace("{table}", db.quote(tmp)))
    uow.execute(f"INSERT INTO {db.quote(tmp)} ({cols}) SELECT {cols} FROM {db.quote(table)}")
    uow.execute(f"DROP TABLE {db.quote(table)}")
    uow.execute(f"ALTER TABLE {db.quote(tmp)} RENAME TO {db.quote(table)}")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
