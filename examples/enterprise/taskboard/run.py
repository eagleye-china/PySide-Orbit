# examples/enterprise/taskboard/run.py
"""工单台 · pyside-orbit 企业级旗舰栈的端到端演示。

它演示的不是"能显示数据"，而是四件生产环境才需要的事：

1. **分页懒加载**：5000 条工单只按 50 条一页往界面里送，首屏不等全表；
2. **未提交改动（Delta）**：改值 / 新增 / 删除都只落内存，界面实时显示待提交条数；
3. **一次事务提交**：点"保存全部"→ 工作线程里开事务 → 字段级 UPDATE + 审计；
4. **草稿不丢**：退出前保存草稿，下次打开原样还原（本地优先）。

跑法::

    python examples/enterprise/taskboard/run.py                 # 5000 条，独立库
    python examples/enterprise/taskboard/run.py --rows 20000    # 加压
    python examples/enterprise/taskboard/run.py --reset         # 重建种子库
    python examples/enterprise/taskboard/run.py --list          # 只打印库摘要

分层（与 ``docs/ENTERPRISE_STACK.md`` 一致）::

    db/  ──>  repositories/  ──>  workers/  ──>  bridge/  ──>  QML
                    │                              │
                    └──> models/  <────────────────┘
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

DEMO_DIR = Path(__file__).resolve().parent


def find_repo_root(start: Path) -> Path:
    """向上探测仓库根（``examples/`` 层级会被整理，写死 parents[n] 必踩坑 70）。"""
    for candidate in (start, *start.parents):
        if (candidate / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit").is_dir():
            return candidate
    raise RuntimeError(f"无法从 {start} 向上定位 pyside-orbit 仓库根")


REPO_ROOT = find_repo_root(DEMO_DIR)
for _p in (REPO_ROOT / "src", DEMO_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from PySide6.QtCore import Property, QObject, Signal  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from pyside_orbit import init_orbit  # noqa: E402
from pyside_orbit.bridge import NovaEntityFacade, NovaField, NovaValidator  # noqa: E402
from pyside_orbit.db import (  # noqa: E402
    NovaDatabase,
    NovaMigration,
    NovaPendingStore,
    ensure_index,
)
from pyside_orbit.repositories import NovaAuditRepository, NovaRepository  # noqa: E402
from pyside_orbit.runtime import install_crash_guard  # noqa: E402
from pyside_orbit.workers import NovaTaskPool  # noqa: E402

DEFAULT_ROWS = 5000
DEFAULT_SEED = 20261209
PAGE_SIZE = 50
SCOPE = "taskboard"

OWNERS = ("张工", "李工", "王工", "赵工", "陈工", "周工")
VERBS = ("更换", "校准", "巡检", "复检", "清洗", "标定", "紧固", "更换")
PARTS = ("阴极钢棒", "阳极导杆", "打壳气缸", "下料阀", "热电偶", "母线软连接",
         "槽壳散热片", "升降机构")
PRIORITIES = (0, 1, 2)          # 0 普通 / 1 紧急 / 2 特急
STATUSES = (0, 1, 2)            # 0 待处理 / 1 处理中 / 2 已完成

SCHEMA = """
CREATE TABLE work_order (
    id         INTEGER PRIMARY KEY,
    ticket     TEXT    NOT NULL UNIQUE,
    title      TEXT    NOT NULL,
    owner      TEXT    NOT NULL DEFAULT '',
    priority   INTEGER NOT NULL DEFAULT 0,
    status     INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT    NOT NULL DEFAULT ''
)
"""

MIGRATIONS = [
    NovaMigration(1, "建工单表", statements=[SCHEMA]),
    NovaMigration(2, "状态索引", up=lambda uow: ensure_index(uow, "work_order", ["status"])),
    NovaMigration(3, "负责人索引", up=lambda uow: ensure_index(uow, "work_order", ["owner"])),
]

COLUMNS = ("ticket", "title", "owner", "priority", "status")


def seed(db: NovaDatabase, rows: int, seed_value: int) -> int:
    """确定性造数（同 seed 同结果，截图与验收可复现）。"""
    rng = random.Random(seed_value)
    payload = []
    for i in range(1, rows + 1):
        payload.append((
            f"WO-{i:06d}",
            f"{rng.choice(VERBS)}{rng.choice(PARTS)}",
            rng.choice(OWNERS),
            rng.choice(PRIORITIES),
            rng.choice(STATUSES),
            "2026-12-09 08:00",
        ))
    with db.unit_of_work(name="seed") as uow:
        uow.executemany(
            "INSERT INTO work_order(ticket, title, owner, priority, status, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)", payload)
    return len(payload)


def open_database(path: Path, *, reset: bool = False) -> NovaDatabase:
    if reset and path.exists():
        path.unlink()
        for suffix in ("-wal", "-shm"):
            extra = path.with_name(path.name + suffix)
            if extra.exists():
                extra.unlink()
    db = NovaDatabase.sqlite(path)
    db.migrate(MIGRATIONS)
    return db


class BoardStats(QObject):
    """顶栏统计：只在主线程读模型计数，不遍历行。"""

    changed = Signal()

    def __init__(self, facade: NovaEntityFacade, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._facade = facade
        facade.pendingChanged.connect(self.changed.emit)
        facade.busyChanged.connect(self.changed.emit)
        facade.pageLoaded.connect(lambda _total: self.changed.emit())

    @Property(int, notify=changed)
    def total(self) -> int:
        return self._facade.total

    @Property(int, notify=changed)
    def loaded(self) -> int:
        return self._facade.loaded

    @Property(int, notify=changed)
    def pending(self) -> int:
        return self._facade.dirtyCount

    @Property(str, notify=changed)
    def statusText(self) -> str:
        return self._facade.statusText

    @Property(bool, notify=changed)
    def busy(self) -> bool:
        return self._facade.busy

    @Property(int, notify=changed)
    def pageSize(self) -> int:
        return PAGE_SIZE


def build_board(db: NovaDatabase) -> tuple[NovaEntityFacade, NovaTaskPool, NovaPendingStore]:
    audit = NovaAuditRepository(db).ensure()
    repo = NovaRepository(db, "work_order", primary_key="id", columns=COLUMNS,
                          audit=audit, default_order="id DESC")
    store = NovaPendingStore(db)
    pool = NovaTaskPool(max_threads=4, database=db)
    validator = NovaValidator([
        NovaField("ticket", str, required=True, max_length=24),
        NovaField("title", str, required=True, max_length=48),
        NovaField("owner", str, max_length=12),
        NovaField("priority", int, choices=PRIORITIES),
        NovaField("status", int, choices=STATUSES),
    ])
    facade = NovaEntityFacade(
        db, repo, columns=COLUMNS, page_size=PAGE_SIZE, pool=pool,
        validator=validator, actor="operator", scope=SCOPE, pending_store=store,
    )
    return facade, pool, store


def print_summary(db: NovaDatabase, board: NovaEntityFacade) -> None:
    print("== 工单台数据集 ==")
    print(f"  工单总数   : {db.scalar('SELECT COUNT(*) FROM work_order')}")
    print(f"  分页       : 每页 {PAGE_SIZE} 条")
    print(f"  审计条数   : {db.scalar('SELECT COUNT(*) FROM orbit_audit_log')}")
    print(f"  草稿       : {'有' if board.hasDraft() else '无'}")
    print(f"  库文件     : {db.config.sqlite_target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="pyside-orbit 企业级旗舰栈 · 工单台演示")
    parser.add_argument("--rows", type=int, default=DEFAULT_ROWS, help="种子行数")
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED, help="随机种子")
    parser.add_argument("--db", default=str(DEMO_DIR / "taskboard.db"), help="库文件路径")
    parser.add_argument("--reset", action="store_true", help="重建库并重新造数")
    parser.add_argument("--list", action="store_true", help="只打印摘要，不启动界面")
    args = parser.parse_args(argv)

    # 崩溃兜底必须早于 QApplication —— 启动期异常同样要走它（见 runtime 文档）
    install_crash_guard(log_dir=DEMO_DIR / "logs", app_name="taskboard",
                        install_qt_handler=False)

    # 先建 GUI 应用再建任何 QObject：facade / pool 都以它为事件循环宿主
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)

    db = open_database(Path(args.db), reset=args.reset)
    if db.scalar("SELECT COUNT(*) FROM work_order") == 0:
        seed(db, args.rows, args.seed)

    facade, pool, _store = build_board(db)
    stats = BoardStats(facade)

    if args.list:
        facade.bootstrap()
        for _ in range(1000):
            app.processEvents()
            if facade.loaded:
                break
            time.sleep(0.002)
        print_summary(db, facade)
        pool.shutdown(1000)
        db.close()
        return 0

    engine = QQmlApplicationEngine()
    init_orbit(engine)
    ctx = engine.rootContext()
    ctx.setContextProperty("board", facade)
    ctx.setContextProperty("boardStats", stats)
    # 坑位 77：setContextProperty 只持弱引用，把对象挂到 app 上保证活到退出
    app._orbit_keep_alive = (facade, stats, pool, db)

    engine.load(str(DEMO_DIR / "main.qml"))
    if not engine.rootObjects():
        print("QML 加载失败：无根对象", file=sys.stderr)
        pool.shutdown(1000)
        return 1

    # 有草稿就问一句要不要还原（真实应用该弹对话框；演示里直接还原并提示）
    facade.bootstrap()
    facade.restoreDraft()

    code = app.exec()
    facade.saveDraft()
    pool.shutdown(2000)
    db.close()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
