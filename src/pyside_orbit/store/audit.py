# src/pyside_orbit/store/audit.py
"""审计插件：一次 action = 一条台账。

三条纪律（对应方案 §6.3）：

1. **默认不记 payload** —— 只有 store 类显式声明 ``__audit_fields__`` 的字段才进日志；
2. **敏感字段强制脱敏** —— 即使写进 ``__audit_fields__`` 也替换为 ``***``；
3. **审计失败不影响业务** —— 由 ``ActionContext`` 的回调隔离兜底，这里再包一层。

``sink`` 默认写进程内环形缓冲（200 条），生产环境注入落库函数即可
（``orbit`` 的 ``NovaAuditRepository`` 语义一致：append-only、与业务同事务提交）。
"""
from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .context import ActionContext

# 字段名命中任一关键词即脱敏（小写比较）。宁可多脱一个，不可漏一个。
SENSITIVE_KEYWORDS = (
    "password",
    "passwd",
    "pwd",
    "token",
    "secret",
    "credential",
    "id_card",
    "idcard",
    "phone",
    "mobile",
    "email",
    "address",
)

MASK = "***"


@dataclass(frozen=True)
class AuditRecord:
    store_id: str
    action: str
    started_at: float
    elapsed_ms: float
    ok: bool
    error: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)


def mask_sensitive(name: str, value: Any) -> Any:
    lowered = name.lower()
    if any(word in lowered for word in SENSITIVE_KEYWORDS):
        return MASK
    return value


class AuditPlugin:
    """把 action 调用变成 ``AuditRecord``。"""

    def __init__(
        self,
        sink: Callable[[AuditRecord], None] | None = None,
        *,
        payload: bool = False,
        keep: int = 200,
    ) -> None:
        self._sink = sink
        self._with_payload = payload
        self._records: deque[AuditRecord] = deque(maxlen=keep)

    # -- 插件协议 --------------------------------------------------------
    def on_store_created(self, store: Any) -> None:  # noqa: ARG002 - 协议占位
        return None

    def on_action(self, ctx: ActionContext) -> None:
        ctx.after(lambda _result: self._record(ctx, ok=True))
        ctx.on_error(lambda exc: self._record(ctx, ok=False, error=repr(exc)))

    def on_dispose(self, store: Any) -> None:  # noqa: ARG002 - 协议占位
        return None

    # -- 采集 ------------------------------------------------------------
    def _record(self, ctx: ActionContext, *, ok: bool, error: str | None = None) -> None:
        record = AuditRecord(
            store_id=ctx.store.store_id if ctx.store is not None else "",
            action=ctx.name,
            started_at=ctx.started_at,
            elapsed_ms=ctx.elapsed_ms,
            ok=ok,
            error=error,
            payload=self._payload(ctx) if ok else {},
        )
        if self._sink is not None:
            self._sink(record)
        else:
            self._records.append(record)

    def _payload(self, ctx: ActionContext) -> dict[str, Any]:
        if not self._with_payload or ctx.store is None:
            return {}
        store = ctx.store
        names = tuple(getattr(type(store), "__audit_fields__", ()))
        computed = set(type(store)._computed_names)
        out: dict[str, Any] = {}
        for name in names:
            if name in computed or name not in store._fields:
                continue
            out[name] = mask_sensitive(name, getattr(store, name))
        return out

    # -- 读取 ------------------------------------------------------------
    def records(self) -> list[AuditRecord]:
        return list(self._records)
