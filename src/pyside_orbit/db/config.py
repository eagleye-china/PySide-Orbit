# src/pyside_orbit/db/config.py
# 数据层第 1 件：连接配置（唯一允许解析 "数据库地址" 的地方）。
"""``NovaDatabaseConfig`` —— 一次声明连接口径，全栈只读它。

设计铁律（本包对外契约）：

* **连接串只在 ``db/`` 出现**。``repositories/`` 以下不知道 URL，``models/`` 与
  ``bridge/`` 连"数据库"这个概念都不需要知道（模型层注入的是 ``fetch_page`` 函数）。
* **换库只改一处**：SQLite 走标准库（零第三方依赖，默认路径）；PostgreSQL /
  MySQL 等走可选 ``sqlalchemy`` 后端，URL 一改即生效，上层零改动。
* **PRAGMA 是配置而非代码**：WAL / 同步级别 / 缓存 / 外键 / 忙等超时全部可在
  配置里调，便于按部署环境（工控机 U 盘 vs 服务器 SSD）差异化。

为什么默认 ``synchronous=NORMAL`` 而不是 ``FULL``：WAL 模式下 ``NORMAL`` 只在
"断电掉最后若干个已提交事务"这一档上弱于 ``FULL``，而写入吞吐高一个量级；
工业现场配 UPS 的场景应选 ``NORMAL``，账务级主机才用 ``FULL`` —— 这是显式
取舍，不是随手设的默认值。
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .errors import NovaDbConfigError

# SQLite 内存库的共享缓存前缀：多线程（QThreadPool）要用同名 URI 才能共享同一份内存库。
MEMORY_PREFIX = "orbit-mem-"


@dataclass(frozen=True)
class NovaDatabaseConfig:
    """数据库连接配置。

    Args:
        url: 连接串。``sqlite:///rel/app.db`` / ``sqlite:////abs/app.db`` /
            ``sqlite://:memory:`` / ``postgresql+psycopg://...`` 等。
        echo: 打印每条 SQL（排查用，生产关）。
        busy_timeout_ms: SQLite 忙等超时；并发写撞锁时的等待上限。
        journal_mode: ``WAL`` / ``DELETE`` / ``MEMORY``；``WAL`` 是读不阻塞写的关键。
        synchronous: ``NORMAL`` / ``FULL`` / ``OFF``（见模块文档的取舍说明）。
        cache_size_kib: 负值语义按 SQLite 约定（KiB）。
        foreign_keys: 是否在每个连接上开 ``PRAGMA foreign_keys``。
        mmap_size: 内存映射字节数，0 = 关闭；大库只读场景可开。
        driver: ``auto`` / ``sqlite`` / ``sqlalchemy``；``auto`` 按 URL 前缀决定。
        pool_size / max_overflow: 仅 ``sqlalchemy`` 后端生效。
        pragmas: 追加/覆盖的 PRAGMA，键为 PRAGMA 名。
    """

    url: str = "sqlite:///orbit.db"
    echo: bool = False
    busy_timeout_ms: int = 5000
    journal_mode: str = "WAL"
    synchronous: str = "NORMAL"
    cache_size_kib: int = 64000
    foreign_keys: bool = True
    mmap_size: int = 0
    driver: str = "auto"
    pool_size: int = 5
    max_overflow: int = 10
    pragmas: dict[str, Any] = field(default_factory=dict)

    # ── 构造便捷入口 ───────────────────────────────────────────────
    @classmethod
    def sqlite(cls, path: str | Path = "orbit.db", **kwargs: Any) -> NovaDatabaseConfig:
        """文件型 SQLite 配置；相对路径按进程工作目录解析（SQLite 原生语义）。"""
        return cls(url=f"sqlite:///{Path(path).as_posix()}", **kwargs)

    @classmethod
    def memory(cls, name: str = "shared", **kwargs: Any) -> NovaDatabaseConfig:
        """共享缓存内存库：同进程多线程可见同一份数据（测试与临时工作区用）。"""
        kwargs.setdefault("journal_mode", "MEMORY")
        kwargs.setdefault("synchronous", "OFF")
        return cls(url=f"sqlite://{MEMORY_PREFIX}{name}", **kwargs)

    @classmethod
    def from_env(cls, var: str = "ORBIT_DATABASE_URL", **kwargs: Any) -> NovaDatabaseConfig:
        """从环境变量取 URL（部署期注入，代码零改动）。"""
        url = os.environ.get(var, "").strip()
        if not url:
            raise NovaDbConfigError(f"环境变量 {var} 未设置")
        return cls(url=url, **kwargs)

    # ── 派生属性 ───────────────────────────────────────────────────
    @property
    def is_sqlite(self) -> bool:
        return self.url.startswith("sqlite:")

    @property
    def is_memory(self) -> bool:
        return self.is_sqlite and MEMORY_PREFIX in self.url

    @property
    def sqlite_target(self) -> str:
        """SQLite 的 ``database`` 参数；内存库返回共享缓存 URI。

        解析口径与 SQLAlchemy 一致：``sqlite:///rel.db`` 为相对路径，
        ``sqlite:////abs/rel.db`` 为绝对路径（第四个斜杠起算作根）。
        """
        if not self.is_sqlite:
            raise NovaDbConfigError(f"不是 SQLite URL：{self.url}")
        raw = self.url[len("sqlite:"):]
        if MEMORY_PREFIX in raw:
            name = raw.split(MEMORY_PREFIX, 1)[1] or "shared"
            return f"file:{MEMORY_PREFIX}{name}?mode=memory&cache=shared"
        if raw.startswith("///"):
            body = raw[3:]
        elif raw.startswith("//"):
            body = raw[2:]
        else:
            body = raw
        return body or ":memory:"

    @property
    def resolved_driver(self) -> str:
        """实际后端：``sqlite`` 或 ``sqlalchemy``。"""
        if self.driver == "auto":
            return "sqlite" if self.is_sqlite else "sqlalchemy"
        if self.driver not in ("sqlite", "sqlalchemy"):
            raise NovaDbConfigError(f"未知 driver：{self.driver}")
        if self.driver == "sqlite" and not self.is_sqlite:
            raise NovaDbConfigError("driver=sqlite 只接受 sqlite: 开头的 URL")
        return self.driver

    def effective_pragmas(self) -> dict[str, Any]:
        """首次连接要执行的 PRAGMA 集合（配置值 + 用户覆盖）。"""
        base: dict[str, Any] = {
            "foreign_keys": "ON" if self.foreign_keys else "OFF",
            "busy_timeout": int(self.busy_timeout_ms),
            "synchronous": self.synchronous,
            "cache_size": -abs(int(self.cache_size_kib)),
        }
        if self.journal_mode and not self.is_memory:
            base["journal_mode"] = self.journal_mode
        if self.mmap_size:
            base["mmap_size"] = int(self.mmap_size)
        base.update(self.pragmas)
        return base

    def describe(self) -> str:
        """给日志/诊断用的一句话；**带口令的 URL 一律打码，SQLite 路径可打印**。"""
        if self.is_sqlite:
            return f"sqlite:{self.sqlite_target}"
        scheme, _, rest = self.url.partition("://")
        host = rest.split("/", 1)[0]
        host = host.split("@", 1)[1] if "@" in host else host
        return f"{scheme}://***@{host}"
