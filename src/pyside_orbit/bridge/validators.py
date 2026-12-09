# src/pyside_orbit/bridge/validators.py
# 桥接层第 1 件：QML → Python 的入口校验。
"""入口校验：脏数据在触达数据库之前就被挡住。

## 为什么校验在桥接层，不在界面

QML 里的 ``TextField`` 约束的是"键盘能输什么"，不是"业务允许什么"。用户可以
粘贴、可以用脚本改属性、可以绕过任何 ``validator``。所以**唯一的可信边界是
Python 收到值的那一刻** —— 也就是桥接层的 Slot 入口。

## 两种后端

* **Pydantic 模型**（宿主已装 pydantic 时首选）：``NovaValidator.from_pydantic(TaskIn)``
  直接复用宿主的领域模型，一条规则不用重写。
* **字段声明**（零依赖兜底）：``NovaValidator([NovaField("title", str, required=True)])``
  够覆盖"必填 / 类型 / 范围 / 枚举 / 长度"这五类最常见的入口约束。

## 两个入口，两种严格度

* ``validate(payload)``：整表校验（提交前用），必填项缺失即失败。
* ``check_value(key, value)``：单字段校验（``setField`` 用），只卡类型/范围/枚举，
  **不卡必填** —— 否则用户删掉一个字符想重输时会被当场判定非法，体验很差。
  必填由提交前的整表校验兜底。

两者返回结构化的 ``codes``（``required`` / ``type`` / ``choices`` / ``min`` /
``max`` / ``length``），调用方按码分流，不必去 match 中文文案。
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

_MISSING = object()

CODE_REQUIRED = "required"
CODE_TYPE = "type"
CODE_CHOICES = "choices"
CODE_MIN = "min"
CODE_MAX = "max"
CODE_LENGTH = "length"


@dataclass(frozen=True)
class NovaValidation:
    """校验结果。``clean`` 是**已做类型转换**的副本，可直接落库。"""

    ok: bool
    clean: dict[str, Any] = field(default_factory=dict)
    errors: tuple[str, ...] = ()
    field_errors: dict[str, str] = field(default_factory=dict)
    codes: dict[str, str] = field(default_factory=dict)

    def message(self) -> str:
        return "；".join(self.errors)


@dataclass(frozen=True)
class NovaField:
    """一个字段的入口约束。

    Args:
        key: 字段名。
        type: 目标类型（``str`` / ``int`` / ``float`` / ``bool``）；``None`` 表示不转换。
        required: 必填（``None`` 与空串都算缺失）。
        default: 缺失时的默认值。
        choices: 枚举白名单。
        minimum / maximum: 数值范围。
        max_length: 字符串长度上限。
        coerce: 自定义转换（优先于 ``type``，抛异常即视为校验失败）。
    """

    key: str
    type: type | None = str
    required: bool = False
    default: Any = None
    choices: Sequence[Any] = ()
    minimum: float | None = None
    maximum: float | None = None
    max_length: int | None = None
    coerce: Callable[[Any], Any] | None = None


def _check(spec: NovaField, raw: Any) -> tuple[bool, Any, str, str]:
    """单字段校验，返回 ``(ok, value, message, code)``。"""
    empty = raw is _MISSING or raw is None or raw == ""
    if empty:
        if spec.required:
            return False, None, f"{spec.key} 不能为空", CODE_REQUIRED
        return True, spec.default, "", ""
    try:
        value = spec.coerce(raw) if spec.coerce else _cast(raw, spec.type)
    except (TypeError, ValueError):
        expected = getattr(spec.type, "__name__", "值")
        return False, None, f"{spec.key} 类型应为 {expected}", CODE_TYPE
    if spec.choices and value not in spec.choices:
        options = "/".join(map(str, spec.choices))
        return False, None, f"{spec.key} 只能是 {options}", CODE_CHOICES
    if spec.minimum is not None and value < spec.minimum:
        return False, None, f"{spec.key} 不能小于 {spec.minimum}", CODE_MIN
    if spec.maximum is not None and value > spec.maximum:
        return False, None, f"{spec.key} 不能大于 {spec.maximum}", CODE_MAX
    if spec.max_length is not None and len(str(value)) > spec.max_length:
        return False, None, f"{spec.key} 长度不能超过 {spec.max_length}", CODE_LENGTH
    return True, value, "", ""


class NovaValidator:
    """组合校验器。"""

    def __init__(self, fields: Sequence[NovaField] = (), *,
                 model: Any = None, allow_extra: bool = True) -> None:
        self.fields = tuple(fields)
        self._by_key = {f.key: f for f in self.fields}
        self._model = model
        self._allow_extra = allow_extra

    @classmethod
    def from_pydantic(cls, model: Any) -> NovaValidator:
        """用 Pydantic 模型做校验（pydantic 不在时延后报错，不影响 import）。"""
        return cls(model=model)

    # ── 整表校验 ─────────────────────────────────────────────────
    def validate(self, payload: Mapping[str, Any] | None) -> NovaValidation:
        data = dict(payload or {})
        if self._model is not None:
            return self._validate_pydantic(data)
        errors: list[str] = []
        field_errors: dict[str, str] = {}
        codes: dict[str, str] = {}
        clean: dict[str, Any] = {
            k: v for k, v in data.items() if k in self._by_key or self._allow_extra
        }

        for spec in self.fields:
            raw = data.get(spec.key, _MISSING)
            if raw is _MISSING and not spec.required:
                clean.pop(spec.key, None)
                if spec.default is not None:
                    clean[spec.key] = spec.default
                continue
            ok, value, message, code = _check(spec, raw)
            if not ok:
                errors.append(message)
                field_errors[spec.key] = message
                codes[spec.key] = code
                clean.pop(spec.key, None)
                continue
            if code == "" and value is None and raw is _MISSING:
                clean.pop(spec.key, None)
            else:
                clean[spec.key] = value

        return NovaValidation(ok=not errors, clean=clean, errors=tuple(errors),
                              field_errors=field_errors, codes=codes)

    # ── 单字段校验（setField 用） ────────────────────────────────
    def check_value(self, key: str, value: Any) -> tuple[bool, Any, str, str]:
        """只校验一列：类型 / 枚举 / 范围 / 长度；**空值不当作必填违规**。"""
        spec = self._by_key.get(key)
        if spec is None:
            return True, value, "", ""
        raw = _MISSING if value is None or value == "" else value
        if raw is _MISSING:
            return True, value, "", ""
        return _check(spec, raw)

    def _validate_pydantic(self, data: dict[str, Any]) -> NovaValidation:
        try:
            obj = self._model.model_validate(data)
        except Exception as exc:  # noqa: BLE001 - pydantic ValidationError 形态多变
            details: dict[str, str] = {}
            codes: dict[str, str] = {}
            messages: list[str] = []
            for err in getattr(exc, "errors", lambda: [])():
                loc = ".".join(str(p) for p in err.get("loc", ())) or "输入"
                msg = str(err.get("msg", "校验失败"))
                details[loc] = msg
                codes[loc] = str(err.get("type", "invalid"))
                messages.append(f"{loc}: {msg}")
            if not messages:
                messages.append(str(exc))
            return NovaValidation(ok=False, errors=tuple(messages),
                                  field_errors=details, codes=codes)
        dumped = obj.model_dump() if hasattr(obj, "model_dump") else dict(obj)
        return NovaValidation(ok=True, clean=dumped)


def _cast(value: Any, target: type | None) -> Any:
    if target is None or target is Any:
        return value
    if target is bool:
        if isinstance(value, str):
            lowered = value.strip().lower()
            if lowered in ("1", "true", "yes", "on", "是"):
                return True
            if lowered in ("0", "false", "no", "off", "否", ""):
                return False
            raise ValueError(f"无法转成 bool：{value!r}")
        return bool(value)
    if target is int:
        if isinstance(value, bool):
            return int(value)
        return int(str(value).strip()) if isinstance(value, str) else int(value)
    if target is float:
        return float(str(value).strip()) if isinstance(value, str) else float(value)
    if target is str:
        if isinstance(value, (dict, list)):
            raise ValueError("不能把容器转成字符串")
        return str(value)
    return target(value)
