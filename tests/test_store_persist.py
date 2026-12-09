# tests/test_store_persist.py
# NovaStore P3：恢复、迁移、损坏处理、to_persisted 重置。
from __future__ import annotations

import json

import pytest

from pyside_orbit.store import (
    JsonFileBackend,
    MemoryBackend,
    NovaStore,
    PersistPlugin,
    StoreRegistry,
    action,
    store,
)

HYDRATED: list[str] = []


@store("t:settings")
class Settings(NovaStore):
    def __init__(self) -> None:
        super().__init__()
        self.theme: str = "light"
        self.lang: str = "zh"
        self.font_size: int = 12

    @action
    def set_theme(self, theme: str) -> None:
        self.patch(theme=theme)

    def after_hydrate(self) -> None:
        HYDRATED.append(self.theme)


@pytest.fixture
def plugin_isolation(qt_app):
    before = list(StoreRegistry.plugins())
    HYDRATED.clear()
    yield
    StoreRegistry._plugins[:] = before  # noqa: SLF001 - 测试隔离


# ------------------------------------------------------------------ 基本
def test_save_and_restore(plugin_isolation):
    backend = MemoryBackend()
    StoreRegistry.use(PersistPlugin(backend))

    s = Settings()
    s.set_theme("dark")
    saved = backend.load("t:settings")
    assert saved == {"version": 1, "state": {"theme": "dark", "lang": "zh", "font_size": 12}}

    restored = Settings()
    assert restored.theme == "dark"
    assert HYDRATED == ["dark"]


def test_first_run_sets_persisted_snapshot(plugin_isolation):
    StoreRegistry.use(PersistPlugin(MemoryBackend()))
    s = Settings()
    s.set_theme("dark")
    s.reset(strategy="to_persisted")
    assert s.theme == "light", "首次运行没有盘上数据，to_persisted 应回落到初值基线"


def test_reset_to_persisted_after_hydrate(plugin_isolation):
    backend = MemoryBackend({"t:settings": {"version": 1, "state": {"theme": "dark", "lang": "zh", "font_size": 12}}})
    StoreRegistry.use(PersistPlugin(backend))
    s = Settings()
    assert s.theme == "dark"
    s.theme = "light"  # 非 action 写，不落盘
    s.reset(strategy="to_persisted")
    assert s.theme == "dark", "to_persisted 应回到盘上那一版"


# ------------------------------------------------------------------ 迁移
def test_migration_chain(plugin_isolation):
    backend = MemoryBackend({"t:settings": {"version": 1, "state": {"theme": "dark", "lang": "zh"}}})

    def v1_to_v2(state: dict) -> dict:
        state = dict(state)
        state["font_size"] = 14
        return state

    StoreRegistry.use(PersistPlugin(backend, version=2, migrations={1: v1_to_v2}))
    s = Settings()
    assert (s.theme, s.font_size) == ("dark", 14)


def test_no_migration_path_rejected(plugin_isolation):
    backend = MemoryBackend({"t:settings": {"version": 0, "state": {"theme": "dark", "lang": "zh", "font_size": 12}}})
    StoreRegistry.use(PersistPlugin(backend, version=3))
    s = Settings()
    assert s.theme == "light", "无迁移路径时必须回初值，不能猜"
    assert s.diagnostics()["persist_failures"] >= 1
    assert backend.load("t:settings")["state"]["theme"] == "dark", "盘上数据不得被覆盖"


def test_future_version_rejected(plugin_isolation):
    backend = MemoryBackend({"t:settings": {"version": 9, "state": {"theme": "dark", "lang": "zh", "font_size": 12}}})
    StoreRegistry.use(PersistPlugin(backend, version=1))
    assert Settings().theme == "light"


# ------------------------------------------------------------------ 损坏
def test_corrupt_json_file(plugin_isolation, tmp_path):
    path = tmp_path / "t_settings.json"
    path.write_text("{not json", encoding="utf-8")
    StoreRegistry.use(PersistPlugin(JsonFileBackend(tmp_path)))
    s = Settings()
    assert s.theme == "light"
    assert s.diagnostics()["persist_failures"] >= 1
    assert path.read_text(encoding="utf-8") == "{not json", "损坏文件不得被覆盖"


def test_missing_field_payload_rejected(plugin_isolation):
    backend = MemoryBackend({"t:settings": {"version": 1, "state": {"theme": "dark"}}})
    StoreRegistry.use(PersistPlugin(backend))
    s = Settings()
    assert s.theme == "light"
    assert s.diagnostics()["persist_failures"] >= 1


def test_unknown_field_payload_rejected(plugin_isolation):
    backend = MemoryBackend(
        {"t:settings": {"version": 1, "state": {"theme": "dark", "lang": "zh", "font_size": 12, "x": 1}}}
    )
    StoreRegistry.use(PersistPlugin(backend))
    assert Settings().theme == "light"


# ------------------------------------------------------------------ 落盘
def test_json_backend_roundtrip(plugin_isolation, tmp_path):
    StoreRegistry.use(PersistPlugin(JsonFileBackend(tmp_path)))
    Settings().set_theme("solarized")
    raw = json.loads((tmp_path / "t_settings.json").read_text(encoding="utf-8"))
    assert raw["state"]["theme"] == "solarized"

    HYDRATED.clear()
    assert Settings().theme == "solarized"


def test_save_failure_counted(plugin_isolation):
    class BrokenBackend:
        def load(self, store_id: str):
            return None

        def save(self, store_id: str, payload: dict) -> None:
            raise OSError("disk full")

    StoreRegistry.use(PersistPlugin(BrokenBackend()))
    s = Settings()
    s.set_theme("dark")
    assert s.diagnostics()["persist_failures"] >= 1


def test_persist_plugin_validates_version():
    with pytest.raises(ValueError):
        PersistPlugin(MemoryBackend(), version=0)
