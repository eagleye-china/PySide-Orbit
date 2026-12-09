# src/pyside_orbit/store/base.py
"""``NovaStore`` 基类：Qt 响应式 + 受控写入口 + 诊断。

设计上它只做四件事（其余全部交给 ``@store`` 装饰器）：

1. **受控写**：``patch`` / ``patch_with`` / ``reset`` 是唯一的批量入口；
2. **可订阅**：``subscribe`` 只挂叶子字段（computed 的 changed 不触发，见合同测试 3）；
3. **可诊断**：``diagnostics()`` 给出计数器快照，不依赖日志；
4. **可销毁**：``dispose`` 断开全部连接并拒绝后续写入。

**它不缓存行数据**。行归 ``NovaRecordModel``，store 只放视图态与会话态 ——
两套真相是这类架构最常见的翻车点（方案 §11.2）。
"""
from __future__ import annotations

import contextlib
import copy
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any, ClassVar

from PySide6.QtCore import QCoreApplication, QObject, QThread, QTimer

from .context import ActionContext, Handle, Subscription
from .errors import FieldViolation, StoreDisposedError, StoreRegistrationError
from .guard import GuardCounters

# 这些名字不是 state 字段：QObject 自带 + 本基类的视图属性
# （property 也会被 auto_properties 注册成 Q_PROPERTY，所以必须在这里排除，
#  否则 ``disposed`` / ``store_id`` 会混进 state 快照与订阅面）。
_STORE_INTERNAL = frozenset({"objectName", "state", "store_id", "disposed"})

_VALID_RESET_STRATEGIES = ("to_initial", "to_persisted")


def same_value(left: Any, right: Any) -> bool:
    """值相等判定，供 patch 过滤未变字段。

    对 list / dict / 自定义 ``__eq__`` 都可能返回非 bool（numpy、pandas 的数组比较），
    所以统一 ``bool(...)`` 且异常按「不等」处理 —— 宁可多发一次信号，不可漏发。
    """
    if left is right:
        return True
    try:
        return bool(left == right)
    except Exception:  # noqa: BLE001 - 比较失败按不等处理，避免吞掉真实变更
        return False


class NovaStore(QObject):
    """所有 store 的基类。必须配合 ``@store("id")`` 使用（装饰器负责装属性和守卫）。"""

    _store_id: ClassVar[str] = ""
    _computed_names: ClassVar[tuple[str, ...]] = ()
    _computed_deps: ClassVar[dict[str, tuple[str, ...]]] = {}
    _fields_cache: ClassVar[frozenset[str] | None] = None
    _deps_warned: ClassVar[tuple[str, ...]] = ()

    # 子类可覆盖：持久化 store 的 reset 语义
    reset_strategy: ClassVar[str] = "to_initial"

    def __init__(self) -> None:
        super().__init__()
        object.__setattr__(self, "_store_ready", False)
        object.__setattr__(self, "_action_depth", 0)
        object.__setattr__(self, "_batch_depth", 0)
        object.__setattr__(self, "_pending", [])
        object.__setattr__(self, "_subs", [])
        object.__setattr__(self, "_action_hooks", [])
        object.__setattr__(self, "_disposed", False)
        object.__setattr__(self, "_snapshot", {})
        object.__setattr__(self, "_persisted_snapshot", None)
        object.__setattr__(self, "_counters", GuardCounters())
        object.__setattr__(self, "_loop_notify", 0)
        object.__setattr__(self, "_loop_notify_max", 0)
        object.__setattr__(self, "_plugins", tuple(_registry_plugins()))

    # ------------------------------------------------------------ 身份
    @property
    def store_id(self) -> str:
        return type(self)._store_id

    # ------------------------------------------------------------ 字段面
    def _scan_fields(self) -> frozenset[str]:
        mo = self.metaObject()
        return frozenset(
            mo.property(i).name()
            for i in range(mo.propertyCount())
            if mo.property(i).name() not in _STORE_INTERNAL
        )

    @property
    def _fields(self) -> frozenset[str]:
        """字段集（类级缓存）。每写都扫 metaobject 是 4.0x 开销，缓存后 1.7x。"""
        cls = type(self)
        cache = cls._fields_cache
        if cache is None:
            cache = self._scan_fields()
            cls._fields_cache = cache
        return cache

    @property
    def _leaf_fields(self) -> tuple[str, ...]:
        computed = set(type(self)._computed_names)
        return tuple(sorted(self._fields - computed))

    def _leaf_fields_ordered(self) -> tuple[str, ...]:
        """按 metaobject 声明顺序返回叶子字段（快照与 state 的键序稳定，便于对账）。"""
        computed = set(type(self)._computed_names)
        mo = self.metaObject()
        return tuple(
            mo.property(i).name()
            for i in range(mo.propertyCount())
            if mo.property(i).name() not in _STORE_INTERNAL
            and mo.property(i).name() not in computed
        )

    # ------------------------------------------------------------ 只读视图
    @property
    def state(self) -> dict[str, Any]:
        """叶子字段的深拷贝快照（非活引用）。改它不会影响 store。"""
        out: dict[str, Any] = {}
        for name in self._leaf_fields_ordered():
            out[name] = copy.deepcopy(getattr(self, name))
        return out

    def dependencies(self) -> dict[str, tuple[str, ...]]:
        """computed 名 → 摊平后的叶子依赖。注册期产物，可直接打印排障。"""
        return dict(type(self)._computed_deps)

    # ------------------------------------------------------------ 受控写
    @contextmanager
    def _batch(self) -> Iterator[None]:
        """批量提交：最外层统一 blockSignals → 写 → 解除 → 逐键补发一次。

        **必须逐键补发**：只解除屏蔽而不补发，QML 绑定会定格在旧值（合同测试 6）。
        嵌套调用由 ``_batch_depth`` 合并，只有最外层做屏蔽与补发。
        """
        outer = self._batch_depth == 0
        if outer:
            object.__setattr__(self, "_pending", [])
            self.blockSignals(True)
        object.__setattr__(self, "_batch_depth", self._batch_depth + 1)
        try:
            yield
        finally:
            object.__setattr__(self, "_batch_depth", self._batch_depth - 1)
            if outer:
                self.blockSignals(False)
                pending = self._pending
                object.__setattr__(self, "_pending", [])
                if pending:
                    for name in pending:
                        signal = getattr(self, f"{name}Changed", None)
                        if signal is not None:
                            signal.emit()
                    # 只补发叶子**不够**：Qt 的 computed 绑定不走叶子信号，屏蔽期间
                    # 依赖变更不会触发它的重算通知，实测会定格在旧值。必须再补发
                    # 每个 computed 的 xxxChanged（只读属性信号，emit 合法）。
                    for name in type(self)._computed_names:
                        signal = getattr(self, f"{name}Changed", None)
                        if signal is not None:
                            signal.emit()
                self._observe_notify(len(pending), len(self._subs))

    def patch(self, **values: Any) -> list[str]:
        """一次写多字段，返回实际变化的字段名（顺序 = 入参顺序）。

        1. 过滤「值未变」的键（Qt 同值赋值本来也不发信号，这里省的是跨语言回调）；
        2. ``blockSignals`` → 写 → 解除；
        3. **逐键补发 ``xxxChanged`` 一次** —— 少了这步 QML 绑定定格。
        """
        self._ensure_alive()
        self._guard_thread("patch")
        unknown = set(values) - self._fields
        if unknown:
            raise FieldViolation(
                f"{type(self).__name__} 无此字段: {sorted(unknown)}；"
                f"字段集: {sorted(self._fields)}"
            )
        computed = set(values) & set(type(self)._computed_names)
        if computed:
            raise FieldViolation(f"computed 只读，不能 patched: {sorted(computed)}")

        changed = [k for k, v in values.items() if not same_value(getattr(self, k), v)]
        if not changed:
            return []
        with self._batch():
            object.__setattr__(self, "_action_depth", self._action_depth + 1)
            try:
                for name in changed:
                    setattr(self, name, values[name])
            finally:
                object.__setattr__(self, "_action_depth", self._action_depth - 1)
        return changed

    def patch_with(self, mutate: Callable[[NovaStore], Any]) -> Any:
        """回调式批量改（等价 Pinia ``$patch(fn)``）。

        回调内读到的**永远是最新值**（写立即生效），但信号在回调返回后统一补发一次 ——
        既保证逻辑正确，又不让 QML 看到中间态。
        """
        self._ensure_alive()
        with self._batch():
            object.__setattr__(self, "_action_depth", self._action_depth + 1)
            try:
                return mutate(self)
            finally:
                object.__setattr__(self, "_action_depth", self._action_depth - 1)

    def reset(self, strategy: str | None = None) -> list[str]:
        """回到快照：默认 ``to_initial``（实例化末尾冻结的深拷贝）。"""
        self._ensure_alive()
        mode = strategy or type(self).reset_strategy
        if mode not in _VALID_RESET_STRATEGIES:
            raise ValueError(f"未知 reset_strategy: {mode!r}")
        if mode == "to_persisted":
            snap = self._persisted_snapshot
            if snap is None:
                self._counters.note("persist_failures", "reset(to_persisted) 无持久化快照，回落 to_initial")
                snap = self._snapshot
        else:
            snap = self._snapshot
        if not snap:
            return []
        return self.patch(**copy.deepcopy(snap))

    def replace_state(self, values: dict[str, Any]) -> list[str]:
        """全量替换：``values`` 必须覆盖所有叶子字段（快照回滚用）。

        少键即报错，不做「缺的保持原样」—— 那会让「回滚」变成「部分回滚」，
        而部分回滚在界面上的表现是「改了一半」。
        """
        missing = set(self._leaf_fields) - set(values)
        if missing:
            raise FieldViolation(f"replace_state 缺字段: {sorted(missing)}")
        extra = set(values) - self._fields
        if extra:
            raise FieldViolation(f"replace_state 含未知字段: {sorted(extra)}")
        return self.patch(**values)

    # ------------------------------------------------------------ 订阅
    def subscribe(
        self,
        cb: Callable[[str, Any], None],
        *,
        fields: tuple[str, ...] | None = None,
    ) -> Subscription:
        """订阅叶子字段变化：``cb(name, value)``。

        只能订阅叶子：``@computed`` 的 ``xxxChanged`` 不随依赖触发（合同测试 3），
        挂上去就是「永不回调」。
        """
        self._ensure_alive()
        names = fields if fields is not None else self._leaf_fields_ordered()
        computed = set(type(self)._computed_names)
        for name in names:
            if name in computed:
                raise FieldViolation(f"不能订阅 computed: {name}（订阅它的叶子依赖）")
            if name not in self._fields:
                raise FieldViolation(f"未知字段: {name}")

        sub = Subscription(on_dispose=self._drop_sub)
        for name in names:
            signal = getattr(self, f"{name}Changed", None)
            if signal is None:  # pragma: no cover - 属性存在则信号必存在
                continue

            def handler(_name: str = name) -> None:
                try:
                    cb(_name, getattr(self, _name))
                except BaseException as exc:  # noqa: BLE001 - 订阅回调异常隔离
                    self._counters.note("hook_errors", f"subscribe({_name}): {exc!r}")

            sub._add(signal, handler)
        self._subs.append(sub)
        return sub

    def _drop_sub(self, sub: Subscription) -> None:
        with contextlib.suppress(ValueError):
            self._subs.remove(sub)

    def on_action(self, cb: Callable[[ActionContext], None]) -> Handle:
        """动作拦截器：每次 ``@action`` 调用前收到 ``ActionContext``。"""
        self._ensure_alive()
        handle = Handle(on_dispose=self._drop_hook)

        def wrapper(ctx: ActionContext) -> None:
            try:
                cb(ctx)
            except BaseException as exc:  # noqa: BLE001 - 拦截器异常隔离
                self._counters.note("hook_errors", f"on_action: {exc!r}")

        self._action_hooks.append((handle, wrapper))
        return handle

    def _drop_hook(self, handle: Handle) -> None:
        self._action_hooks[:] = [
            (h, cb) for (h, cb) in self._action_hooks if h is not handle
        ]

    # ------------------------------------------------------------ 生命周期
    def dispose(self) -> None:
        """断订阅、断钩子、通知插件、置 disposed。幂等。"""
        if self._disposed:
            return
        for sub in list(self._subs):
            sub.dispose()
        self._subs.clear()
        for hook in list(self._action_hooks):
            hook.dispose()
        self._action_hooks.clear()
        for plugin in self._plugins:
            try:
                plugin.on_dispose(self)
            except Exception as exc:  # noqa: BLE001 - 插件清理失败不影响主体
                self._counters.note("hook_errors", f"plugin.on_dispose({plugin!r}): {exc!r}")
        object.__setattr__(self, "_disposed", True)

    @property
    def disposed(self) -> bool:
        return self._disposed

    def _ensure_alive(self) -> None:
        if self._disposed:
            self._counters.note("writes_after_dispose", "dispose 后访问")
            raise StoreDisposedError(f"store {self.store_id!r} 已 dispose，不可再读写")

    # ------------------------------------------------------------ 诊断
    def diagnostics(self) -> dict[str, Any]:
        return {
            "store_id": self.store_id,
            "fields": len(self._fields),
            "computed": len(type(self)._computed_names),
            "subscriptions": len(self._subs),
            "action_hooks": len(self._action_hooks),
            **self._counters.as_dict(),
            "notify_per_loop_max": self._loop_notify_max,
            "violations_total": self._counters.violations,
            "violations_tail": list(self._counters.tail),
            "disposed": self._disposed,
            "degraded": False,  # 聚合降级模式未实现（见 docs/STORE.md §性能护栏）
            "reset_strategy": type(self).reset_strategy,
            "plugins": [type(p).__name__ for p in self._plugins],
        }

    # ------------------------------------------------------------ 内部
    def _observe_notify(self, keys: int, subscribers: int) -> None:
        """记录通知量与订阅成本；「单循环」计数用 0ms 定时器在循环结束时归零。

        没有事件循环（纯单元测试 / 脚本）时不排定时器，此时
        ``notify_per_loop_max`` 退化为「单次提交的最大通知数」—— ``diagnostics``
        里同时给出 ``notify_max_batch``，两者口径不同，不混算。
        """
        self._counters.observe_notify(keys, subscribers)
        if keys == 0:
            return
        if self._loop_notify == 0:
            app = QCoreApplication.instance()
            if app is not None:
                QTimer.singleShot(0, self._reset_loop)
        object.__setattr__(self, "_loop_notify", self._loop_notify + keys)
        if self._loop_notify > self._loop_notify_max:
            object.__setattr__(self, "_loop_notify_max", self._loop_notify)

    def _reset_loop(self) -> None:
        # C++ 对象已销毁时写 Python 属性会抛 RuntimeError，忽略即可。
        with contextlib.suppress(RuntimeError):
            object.__setattr__(self, "_loop_notify", 0)

    def _note(self, kind: str, detail: str) -> None:
        self._counters.note(kind, detail)

    def _record_hook_error(self, detail: str) -> None:
        self._counters.note("hook_errors", detail)

    def _guard_thread(self, what: str) -> None:
        """跨线程自检。Qt 层不拦跨线程写（实测静默成功），必须自检。"""
        if QThread.currentThread() is not self.thread():
            self._counters.note("cross_thread_writes", f"{what}（线程 {QThread.currentThread()}）")

    # -- 供 @store 装饰器在实例化末尾调用
    def _finalize_init(self) -> None:
        if not getattr(self, "_store_ready", False) and not hasattr(self, "_counters"):
            raise StoreRegistrationError(
                f"{type(self).__name__} 未调用 super().__init__()，NovaStore 内部状态缺失"
            )
        fields = self._fields
        missing = [
            dep for deps in type(self)._computed_deps.values() for dep in deps if dep not in fields
        ]
        if missing:
            raise StoreRegistrationError(
                f"{type(self).__name__} 的 @computed 依赖了未声明字段: {sorted(set(missing))}；"
                f"已声明: {sorted(fields)}"
            )
        for name in self._leaf_fields_ordered():
            value = getattr(self, name)
            if isinstance(value, QObject):
                raise StoreRegistrationError(
                    f"{type(self).__name__}.{name} 是 QObject 裸引用："
                    "state 快照无法深拷贝，请改用数据对象或把子对象做成独立 store"
                )
        object.__setattr__(self, "_snapshot", self.state)
        object.__setattr__(self, "_store_ready", True)
        # 插件在 ready 之后介入：restore 要走完整守卫（字段校验 / 批量补发）。
        for plugin in self._plugins:
            hook = getattr(plugin, "on_store_created", None)
            if hook is None:
                continue
            try:
                hook(self)
            except BaseException as exc:  # noqa: BLE001 - 插件初始化失败不阻止 store 可用
                self._counters.note(
                    "hook_errors", f"plugin.on_store_created({type(plugin).__name__}): {exc!r}"
                )


def _registry_plugins() -> tuple[Any, ...]:
    """延迟导入注册表，避免 base ↔ registry 的循环导入。"""
    from .registry import StoreRegistry

    return StoreRegistry.plugin_snapshot()
