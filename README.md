# pyside-orbit 🌟

> **A stunning, GPU-accelerated desktop application for PySide6.**

**English** | [简体中文](https://github.com/eagleye-china/pyside-orbit/blob/main/README_zh.md)

[![PyPI version](https://img.shields.io/pypi/v/pyside-orbit?color=blue&label=PyPI)](https://pypi.org/project/pyside-orbit/)
[![Python Version](https://img.shields.io/pypi/pyversions/pyside-orbit)](https://pypi.org/project/pyside-orbit/)
[![License](https://img.shields.io/badge/license-MIT-green)](https://github.com/eagleye-china/pyside-orbit/blob/main/LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/eagleye-china/pyside-orbit?style=social)](https://github.com/eagleye-china/pyside-orbit)

## 🤔 Why pyside-orbit?

- 🚀 **Blazing Fast**: Built with pure PySide6 and QML.
- 🎨 **Stunning UI**: Native dark mode, smooth animations.

## 📦 Installation

```bash
pip install pyside-orbit          # runtime: Python ≥ 3.10 · PySide6 ≥ 6.12.0

> Verified on **PySide6 6.12.1** (Qt 6.12 LTS first patch); the runtime floor remains `PySide6>=6.12.0`. See [the verification matrix](docs/QT_COMPATIBILITY.md).
```

## 🚀 Quick Start

```python
from pyside_orbit import __version__
print(f"Version: {__version__}")
```


## 🖼 Demos & Gallery

15 exported types (13 elevated shells + 2 elevated controls): every shell ships with a preview
page and runnable demo; `NovaDataGrid` has its own large-dataset demo (migrated from pyside-nova
in T58, with the `pyside_orbit.datagrid` Python pipeline); since 0.3.0, `NovaSegmented`
(“Trinity” segmented control) adds N-way exclusive switching on a single sliding track
(keyboard + a11y included):

```bash
python examples/gallery/layout_shells.py               # 13-page shell gallery: preview + tuning + light/dark
python examples/layout_shell/desktop/run.py            # one production-grade demo (11 shells in total)
python examples/controls/datagrid_demo/run.py          # NovaDataGrid demo (4000 rows, real virtualization)
python scripts/verify_demos.py                         # 12 demos, one subprocess each (offscreen)
python scripts/verify_gallery.py                       # 13 gallery pages, one subprocess each
```

## 🏛 Enterprise Stack (0.3.0+)

Six layered Python packages that turn "it runs" into "it survives production". Each layer
knows exactly one thing, and dependency direction is enforced by an AST test — not by a
wiki page.

```
QML view  →  bridge/   (orchestrate only: validate → dispatch → feed back)
             workers/  (the only place that knows threads)
             models/   (Qt models; PySide6 only — no DB knowledge at all)
             repositories/  (the only place that writes SQL)
             db/       (the only place that knows the connection string)
             runtime/  (crash hooks + diagnostics)
```

```python
from pyside_orbit.db import NovaDatabase, NovaMigration
from pyside_orbit.repositories import NovaRepository, NovaAuditRepository
from pyside_orbit.bridge import NovaEntityFacade, NovaField, NovaValidator
from pyside_orbit.runtime import install_crash_guard

db = NovaDatabase.sqlite("data/app.db")          # zero third-party deps
db.migrate([NovaMigration(1, "create task", statements=[DDL])])
repo = NovaRepository(db, "task", columns=("title", "done"),
                      audit=NovaAuditRepository(db).ensure())
facade = NovaEntityFacade(db, repo, columns=("title", "done"), page_size=100,
                          validator=NovaValidator([NovaField("title", str, required=True)]))
facade.bootstrap()
```

- **Zero-dependency by default.** SQLite via stdlib `sqlite3` (WAL + thread-local
  connections + `BEGIN IMMEDIATE`); PostgreSQL/MySQL switch on with
  `pip install "pyside-orbit[db]"` — change one URL, nothing above `db/` moves.
- **Migrations without Alembic.** One list + one call. Atomic per version, `ensure_column`
  idempotent, SQLite table-rebuild supported.
- **Field-level delta commit.** FireDAC `CachedUpdates` semantics: editing a cell records
  `(baseline, new)`; saving sends only changed columns, grouped into one `executemany`.
- **Audit in the same transaction.** Every write path (single or batch) leaves a trace that
  rolls back with the business change — an audit never records something that didn't happen.
- **Three crash hooks.** `sys` + `threading` + Qt message handler, because `sys.excepthook`
  alone cannot see worker-thread failures (and `QThreadPool` sees neither).

Full design notes, corrections over the common blueprint, and measured numbers:
[`docs/ENTERPRISE_STACK.md`](docs/ENTERPRISE_STACK.md).
Runnable end-to-end demo: `python examples/enterprise/taskboard/run.py`.

## 🗂 View-state store (0.4.0+)

`pyside_orbit.store` turns Qt's reactivity into a **bounded, guarded, diagnosable** write entry
point, aligned with Pinia (Option Store): **9 contracts equivalent, 2 explicitly not**
(Setup Store and `$`-prefixed names).

```python
from pyside_orbit.store import NovaStore, action, computed, store

@store("cart")
class CartStore(NovaStore):
    def __init__(self) -> None:
        super().__init__()                       # required
        self.items: list = []
        self.tax_rate: float = 0.06

    @computed("items", "tax_rate")               # depend on leaves; computed deps are flattened
    def total(self) -> float:
        return sum(self.items) * (1 + self.tax_rate)

    @action                                      # the only controlled write entry
    def add(self, price: float) -> None:
        self.patch(items=[*self.items, price])
```

```qml
Text { text: "Total $" + cart.total.toFixed(2) }   // updates automatically
```

Scope is **view state / session state**. Row data belongs to `NovaRecordModel`, never to a store
(two sources of truth is the #1 failure mode of this architecture). Six measured pitfalls —
computed's `xxxChanged` never fires, chained computed silently goes stale, `blockSignals` freezes
QML bindings, cross-thread writes succeed silently, dynamically added fields vanish, double
decoration drops fields — are all pinned by
[`tests/test_qtqmlfeatures_contract.py`](tests/test_qtqmlfeatures_contract.py). Run it first on
every Qt upgrade.

Requires **PySide6 ≥ 6.12.0** (`QtQmlFeatures`).
Contracts: [`docs/STORE.md`](docs/STORE.md) · Migration: [`docs/STORE_MIGRATION.md`](docs/STORE_MIGRATION.md) ·
Demo: `python examples/store/cart/run.py`

## 📜 License

MIT License. See [LICENSE](https://github.com/eagleye-china/pyside-orbit/blob/main/LICENSE).

<p align="center"><sub>If this project helps you, you can <a href="https://ifdian.net/a/eagleye168600">buy me a coffee</a> ☕ — entirely optional, no strings attached.</sub></p>
