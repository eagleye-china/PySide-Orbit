# src/pyside_orbit/store/persist.py
"""持久化钩子：**不新建第二套后端**，只定义「存什么 / 怎么恢复」两个契约。

与 ``orbit`` 现有数据层的关系（方案 §9.1）：

* ``pyside_orbit.db.NovaDatabase`` 负责连接、事务、迁移表；
* 本模块的 ``StoreBackend`` 是**注入式**的窄接口 —— store 不 import ``db``
  （分层守卫 ``store: []`` 守着这条），宿主用 ``NovaDatabase`` 包一个适配器传进来即可。

两条硬语义：

1. **损坏或无迁移路径 → 不覆盖、不猜测**：只记 ``persist_failures``，store 回到初值，
   原数据留在盘上等人工处理；
2. **恢复顺序固定**：读盘 → 版本迁移 → 键校验 → ``patch`` 写入 → 冻结
   ``_persisted_snapshot`` → 回调 ``after_hydrate``（重建对象引用是调用方的责任）。
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from .context import ActionContext

Migration = Callable[[dict[str, Any]], dict[str, Any]]


@runtime_checkable
class StoreBackend(Protocol):
    """最窄的持久化接口：读 / 写一份 ``{"version": int, "state": {...}}``。"""

    def load(self, store_id: str) -> dict[str, Any] | None: ...

    def save(self, store_id: str, payload: dict[str, Any]) -> None: ...


def _safe_name(store_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", store_id)


class JsonFileBackend:
    """单文件 JSON 后端（默认实现，零第三方依赖）。

    写入走「临时文件 + ``os.replace``」：断电时要么旧文件完整，要么新文件完整，
    不会留下半个 JSON —— 半截文件会让下次启动直接判损坏。
    """

    def __init__(self, directory: str | Path) -> None:
        self.directory = Path(directory)

    def _path(self, store_id: str) -> Path:
        return self.directory / f"{_safe_name(store_id)}.json"

    def load(self, store_id: str) -> dict[str, Any] | None:
        path = self._path(store_id)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def save(self, store_id: str, payload: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        path = self._path(store_id)
        fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


class MemoryBackend:
    """内存后端（测试 / 演示）。"""

    def __init__(self, initial: Mapping[str, dict[str, Any]] | None = None) -> None:
        self.data: dict[str, dict[str, Any]] = dict(initial or {})

    def load(self, store_id: str) -> dict[str, Any] | None:
        value = self.data.get(store_id)
        return json.loads(json.dumps(value)) if value is not None else None

    def save(self, store_id: str, payload: dict[str, Any]) -> None:
        self.data[store_id] = json.loads(json.dumps(payload))


@dataclass(frozen=True)
class PersistFailure:
    store_id: str
    reason: str
    detail: str = ""


class PersistPlugin:
    """自动恢复 + 动作后落盘。

    Args:
        backend: 读写后端（``JsonFileBackend`` / 宿主自带的 db 适配器）。
        version: 当前 schema 版本（正整数）。
        migrations: ``{旧版本: 迁移函数}``；缺链即判「无迁移路径」。
        autosave: True 时在每次 action 成功后落盘（同步写，调用方自行决定是否放到线程池）。
        on_failure: 失败通知（审计用），异常被吞。
    """

    def __init__(
        self,
        backend: StoreBackend,
        *,
        version: int = 1,
        migrations: Mapping[int, Migration] | None = None,
        autosave: bool = True,
        on_failure: Callable[[PersistFailure], None] | None = None,
    ) -> None:
        if version < 1:
            raise ValueError(f"schema version 必须是正整数: {version}")
        self.backend = backend
        self.version = version
        self.migrations = dict(migrations or {})
        self.autosave = autosave
        self._on_failure = on_failure

    # -- 插件协议 --------------------------------------------------------
    def on_store_created(self, store: Any) -> None:
        self.restore(store)

    def on_action(self, ctx: ActionContext) -> None:
        if not self.autosave or ctx.store is None:
            return
        ctx.after(lambda _result: self.save(ctx.store))

    def on_dispose(self, store: Any) -> None:
        return None

    # -- 恢复 ------------------------------------------------------------
    def restore(self, store: Any) -> bool:
        """返回是否成功恢复。失败一律不覆盖盘上数据。"""
        try:
            raw = self.backend.load(store.store_id)
        except Exception as exc:  # noqa: BLE001 - 损坏文件按失败处理，不炸启动
            self._fail(store, "load_error", repr(exc))
            return False

        if raw is None:
            # 首次运行：以初值为持久化基线，reset(to_persisted) 才有意义。
            object.__setattr__(store, "_persisted_snapshot", store.state)
            return False

        version = int(raw.get("version", 0))
        state = raw.get("state")
        if not isinstance(state, dict):
            self._fail(store, "bad_payload", f"state 不是 dict: {type(state).__name__}")
            return False

        migrated = self._migrate(version, state)
        if migrated is None:
            self._fail(store, "no_migration", f"v{version} → v{self.version}")
            return False

        missing = set(store._leaf_fields) - set(migrated)
        if missing:
            self._fail(store, "missing_fields", f"缺 {sorted(missing)}")
            return False
        unknown = set(migrated) - set(store._fields)
        if unknown:
            self._fail(store, "unknown_fields", f"多 {sorted(unknown)}")
            return False

        store.patch(**migrated)
        object.__setattr__(store, "_persisted_snapshot", store.state)
        hook = getattr(store, "after_hydrate", None)
        if callable(hook):
            hook()
        return True

    def _migrate(self, version: int, state: dict[str, Any]) -> dict[str, Any] | None:
        while version < self.version:
            step = self.migrations.get(version)
            if step is None:
                return None
            state = step(dict(state))
            version += 1
        if version > self.version:
            # 盘上是「未来版本」：降级有信息损失，一律拒绝。
            return None
        return state

    # -- 落盘 ------------------------------------------------------------
    def save(self, store: Any) -> bool:
        try:
            self.backend.save(
                store.store_id,
                {"version": self.version, "state": store.state},
            )
            return True
        except Exception as exc:  # noqa: BLE001
            self._fail(store, "save_error", repr(exc))
            return False

    def _fail(self, store: Any, reason: str, detail: str = "") -> None:
        try:
            store._counters.note("persist_failures", f"{reason}: {detail}")
        except Exception:  # noqa: BLE001 - store 已销毁时不计账
            pass
        if self._on_failure is not None:
            try:
                self._on_failure(PersistFailure(store.store_id, reason, detail))
            except Exception:  # noqa: BLE001
                pass
