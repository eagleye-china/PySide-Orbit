# pyside-orbit 企业级旗舰栈 · 落地方案

> 本文是 `pyside_orbit` 六个业务包（`db` / `repositories` / `models` / `workers` /
> `bridge` / `runtime`）加 `store`（视图态叶子包，0.4.0 起）的**法源**。代码是它的实现，`tests/test_enterprise_layering.py`
> 是它的守卫 —— 任何越过依赖方向的改动都会在那里亮红。
>
> 版本：0.3.0（六层）· 0.4.0 增 `store` · 2026-12-09

---

## 0. 它为什么长在组件库里

大多数"企业级脚手架"是**一个工程模板**：复制一份、改改表名、开始写业务。它的
问题是三个月后分叉 —— 模板 A 修了连接泄漏，模板 B 还在漏，因为两边早已没有共同的上游。

组件库的解法是把"能扛生产的那几件事"做成**有版本号、有测试、有依赖声明**的包：

* 修一次，所有宿主一起受益；
* 分层是**编译期（import 期）可验证**的，不是文档里的口号；
* 它不规定你的目录结构 —— 你仍然可以按自己的方式组织业务代码，只是数据面这几层
  不必再写第四遍。

所以本文描述的不是"一个 app 长什么样"，而是"一个库为宿主提供哪六件东西、边界在哪"。

---

## 1. 七包分工（六层业务栈 + `store`）

```
        ┌──────────────────────────────────────────────┐
        │  QML 视图层   模型 role / 交互 / 主题          │  零 SQL、零 Python 对象拼装
        ├──────────────────────────────────────────────┤
        │  store/       NovaStore（视图态 / 会话态）      │  零内部依赖；持久化与异步由宿主注入
        ├──────────────────────────────────────────────┤
        │  bridge/      NovaEntityFacade                │  只编排：校验 → 派发 → 回灌
        ├──────────────────────────────────────────────┤
        │  workers/     NovaTaskPool / run_in_uow       │  唯一知道"线程"的地方
        ├──────────────────────────────────────────────┤
        │  models/      NovaRecordModel / NovaDeltaSet  │  只依赖 PySide6，不认识数据库
        ├──────────────────────────────────────────────┤
        │  repositories/ NovaRepository / Audit         │  唯一写 SQL 的地方
        ├──────────────────────────────────────────────┤
        │  db/          Engine / UoW / Migration        │  唯一知道连接串的地方
        ├──────────────────────────────────────────────┤
        │  runtime/     install_crash_guard             │  异常现场，不参与业务
        └──────────────────────────────────────────────┘
```

**换数据库只动 `db/config.py` 那一处 URL。** 模型层连"数据库"这个概念都没有 ——
它拿到的是"给我第 100 到 200 行"的结果，至于这结果是 SQLite 查出来的还是接口返回的，
它不关心。

包的物理布局：

```
src/pyside_orbit/
├── db/                  # 数据层：唯一解析连接串
│   ├── config.py        #   NovaDatabaseConfig（URL / PRAGMA / 池）
│   ├── driver.py        #   NovaDriver 协议 + 标准库 sqlite3 实现（默认，零依赖）
│   ├── sqlalchemy_driver.py  # 可选后端：PostgreSQL / MySQL（懒导入）
│   ├── database.py      #   NovaDatabase + NovaUnitOfWork
│   ├── migrations.py    #   NovaMigrator（版本化迁移）
│   ├── pending.py       #   NovaPendingStore（未提交改动落盘）
│   └── errors.py        #   异常族
├── repositories/        # 仓储层：唯一写 SQL
│   ├── base.py          #   CRUD / 分页 / 字段级批量提交
│   └── audit.py         #   append-only 审计台账
├── models/              # 模型层：Qt 视图模型
│   ├── delta.py         #   未提交改动集（三集合 + 撤销语义）
│   └── record_model.py  #   分页 / 单行刷新 / 状态角色
├── workers/             # 异步层
│   └── task.py          #   NovaTask / NovaTaskPool / run_in_uow
├── bridge/              # 桥接层
│   ├── facade.py        #   NovaEntityFacade
│   └── validators.py    #   入口校验（Pydantic 或字段声明）
├── store/               # 视图态层（0.4.0，零内部依赖）
│   ├── base.py          #   NovaStore：patch / reset / subscribe / dispose / diagnostics
│   ├── decorators.py    #   @store / @computed 摊平 / @action
│   ├── registry.py      #   StoreRegistry + 插件协议
│   ├── audit.py         #   审计插件（一条 action 一条台账，敏感字段脱敏）
│   ├── budget.py        #   通知预算插件（按 action 粒度）
│   ├── persist.py       #   持久化钩子（后端注入，不 import db）
│   ├── harness.py       #   StoreHarness（无 GUI 测试台）
│   └── scan.py          #   CI 静态守卫（Pinia 名 / computed 订阅 / 业务直导）
└── runtime/             # 运行期安全
    └── crashguard.py    #   三钩子兜底 + 诊断快照
```

`store` 为什么是叶子：它装的是**视图态与会话态**（筛选、排序、选中、当前用户、主题），
不装行数据。行归 `models`，落盘归 `db` —— 一旦 store 反向 import 其中任何一个，
「组件库」就退化成「框架」，宿主也没法只取视图态那一层。这条由
`tests/test_enterprise_layering.py` 的 `store: []` 用 AST 守着。
完整契约见 [STORE.md](STORE.md)。

---

## 2. 对初版方案的三处修正

初版方案（SQLAlchemy + Alembic + Pydantic 全套）方向是对的，但直接落地会在三个
地方把宿主推进坑里。以下是修正与理由。

### 2.1 Alembic → 自带 `NovaMigrator`

| | Alembic | NovaMigrator |
|---|---|---|
| 依赖 | Mako + MarkupSafe + 传递依赖 | 零 |
| 接入 | `alembic init` + 手改 `env.py` 三处 | 一个 list + 一行 `db.migrate()` |
| 单元 | 脚本目录 + `script_location` | 代码内的 `NovaMigration` 数据 |
| SQLite 加列 | 需 `render_as_batch=True` | `ensure_column()` 一行 |

那三处手改是：`config.attributes['connection']` 注入、`render_as_batch=True`、
URL 与 `alembic.ini` 脱钩。**漏一处就是运行期报错**，而它们都在生成文件里，
升级 Alembic 时还可能被覆盖。

本迁移器的语义保证（都有测试）：版本单调、一版一事务、失败整版回滚且**不记账**、
`ensure_column` 幂等、`rebuild_table` 支持 SQLite 的 batch 重建。

它不是要取代 Alembic —— 它只写标准 SQL，需要 Alembic 的团队完全可以拿同一批表
去跑 Alembic。只是**默认路径**不该为了一个多数人用不到的能力引入 5 个包。

### 2.2 SQLAlchemy 从硬依赖 → 可选后端

`sqlite3` 是标准库，且在桌面场景（WAL + 每线程一连接 + `BEGIN IMMEDIATE`）
性能与可靠性都足够。把它设为默认后端，意味着：

```bash
pip install pyside-orbit          # 纯 QML 组件库 + 零依赖数据层
pip install "pyside-orbit[db]"    # 需要连 PostgreSQL / MySQL 时
```

`NovaDatabase.from_url("postgresql+psycopg://...")` 会自动换到
`NovaSqlAlchemyDriver`，上层零改动 —— **"换库只改 URL"这个承诺依然成立**，
只是它不再是所有人默认要付的代价。

占位符口径一并统一：库内 SQL 一律写 `?`，SQLAlchemy 后端做一次**带词法保护的**
转换（跳过字符串字面量、标识符、注释里的 `?`，`??` 转义为字面 `?`），
paramstyle 不是 `qmark`/`format` 时直接报错而不是猜。

### 2.3 `sys.excepthook` → 三个钩子 + 任务内 try

初版方案只说"`sys.excepthook` 必须在 QApplication 之前设置"。这句话对，但**不够**：

| 出口 | 谁负责 | 初版方案 |
|---|---|---|
| 主线程 / Qt 槽函数 | `sys.excepthook` | ✅ |
| `threading.Thread` | `threading.excepthook` | ❌ 漏 |
| QML / Qt 内部告警 | `qInstallMessageHandler` | ❌ 漏 |
| **QThreadPool 任务** | **只能自己 try/except** | ❌ 漏 |

第四条尤其致命：`QThreadPool` 用的既不是主线程也不是 `threading.Thread`，
上面三个钩子**一个都收不到**。异常会在工作线程里静默消失，表现为"点了保存没反应"。

所以 `workers.NovaTask.run()` 自己 `except BaseException` → `failed(NovaTaskError)`，
把类型 / 消息 / 完整堆栈结构化地送回 GUI 线程。`runtime` 那三个钩子负责其余场景。

另外，`runtime` 文档里写明了一条容易被忽略的边界：**钩子救不回界面状态**。
异常发生处之后的代码不会执行，按钮会卡在 loading —— 所以 `bridge` 里每个 Slot
都自己 `try/except`。两层收口，缺一不可。

---

## 3. 数据层：`NovaDatabase`

```python
from pyside_orbit.db import NovaDatabase, NovaDatabaseConfig

db = NovaDatabase.sqlite("data/app.db")          # 默认：标准库 SQLite + WAL
db = NovaDatabase.from_url(os.environ["DB_URL"]) # 换库：只改这里
db.migrate(MIGRATIONS)                           # 启动即迁移，幂等

with db.unit_of_work() as uow:                   # 事务边界在这里
    uow.execute("INSERT INTO task(title) VALUES (?)", ("写方案",))
    uow.after_commit(model.reload)               # 落库成功后才执行
```

四个刻意的设计：

**每线程一条连接。** SQLite 的连接对象默认禁止跨线程；用一把全局锁串行化会把
读也一起堵死。每线程一连接 + WAL，读写互不阻塞 —— 这才是 `QThreadPool` 场景的
正确姿势。`check_same_thread=False` 只为允许宿主线程关闭工作线程遗留的连接，
不代表鼓励共享。

**写事务一律 `BEGIN IMMEDIATE`。** 默认的 deferred 事务在"先读后写"时要升级锁，
撞上并发写直接 `SQLITE_BUSY`，而且**无法通过 busy_timeout 重试**（升级失败必须
整体重来）。写事务一开始就拿锁，把冲突提前到可以等待的位置。

**嵌套事务用 SAVEPOINT。** 仓储组合调用时不必知道自己在不在大事务里；内层失败
只回滚到 savepoint，外层可以继续，也可以主动放弃。

**提交后回调是刷新的安全点。** UI 只能在数据真正落库后清"未提交"标记。
回调内部抛异常只记日志不中断 —— 一次刷新失败不该让整笔提交看起来失败。

PRAGMA 是配置不是代码：`synchronous=NORMAL` 是显式取舍（WAL 下只弱在"断电掉最后
若干已提交事务"这一档，吞吐高一个量级；账务级主机请改 `FULL`）。

---

## 4. 仓储层：`NovaRepository`

```python
repo = NovaRepository(db, "task", primary_key="id",
                      columns=("title", "done", "prio"),
                      audit=NovaAuditRepository(db).ensure(),
                      default_order="id DESC")

page  = repo.page(offset=0, limit=100)                 # 行 + 总数，同一 where
repo.insert({"title": "写方案"})                        # 单条（自动记审计）
repo.apply_delta(delta.to_payload(), actor="zhang")    # 批量（FireDAC ApplyUpdates）
```

三条线：

**标识符白名单，值全部参数化。** 表名/列名不可能参数化，只能拼进语句，所以走
正则白名单 `[A-Za-z_][A-Za-z0-9_]*`；出现任何其它字符**直接抛错**而不是转义
—— 转义规则千奇百怪，白名单只有一种结果。`ORDER BY` 片段逐项校验，`WHERE`
片段拒绝 `;` 与注释符。

**批量提交是字段级 diff。** 用户改了 20 行里的 3 个单元格，只发 3 条只含变化列的
UPDATE（同列集还能合并成一次 `executemany`）。整行回写看着省事，代价是并发覆盖
别人的改动、触发多余的行级触发器、审计日志里全是"没变的字段也变了"。

**审计全覆盖且同事务。** 单条 `insert/update/delete` 与 `apply_delta` 走同一套
私有 `_insert/_update/_delete`，所以"所有写操作都留痕"这句话是真的。审计与业务
在同一事务里提交：改动回滚，审计也回滚 —— **审计不会记录没发生的事**。

审计只记**变化字段**（新增记全量、删除记主键命中的那一行）。整行快照会让日志表
在一年内膨胀到主业务的数倍，而排查时 99% 的信息量在差异上。台账是 append-only：
不提供 update / delete / truncate，一个能被应用删掉的审计等于没有审计。

---

## 5. 模型层：`NovaRecordModel` + `NovaDeltaSet`

```python
model = NovaRecordModel(["title", "done", "prio"], key_field="id", page_size=100)
model.moreRequested.connect(facade._load_page)   # 该取哪一页，桥接层异步去取
model.setField(0, "done", 1)                     # 只重绘这一行
model.deltaPayload()                             # 喂给 repo.apply_delta / 存草稿
```

**分页状态机。** 初始 `_total = -1`（未知）→ `canFetchMore()` 为真 → 发
`moreRequested` → 桥接层异步取 → `appendPage(rows, total)` 落 total → 到底返回假。
加载中 `_loading` 置真挡住重入：ListView 滚动时会高频询问 `canFetchMore`，
不挡就是请求风暴。

**Delta 的三条硬语义。**

1. **改回原值即出栈。** 而且比对的是 Delta 里记录的**基线值**，不是调用方传来的
   当前值 —— 否则 `0→1→0` 会被记成 `(1, 0)`，既丢掉真正的原始值，又让"改回原样"
   失效（提交时多一次无意义的 UPDATE）。
2. **删除未提交的新增行 = 撤销新增。** 对数据库里不存在的行发 DELETE 轻则影响 0 行
   （静默失败），重则误删同主键的既有记录。所以命中新增集合时从新增里摘掉，
   不进删除集合。
3. **删除要留快照。** 撤销删除必须能原样放回。而且"改了又删"撤销后回到**已修改**
   态，不是"干净"态 —— 那才是用户的心理模型。

**三种状态同构。** `to_payload()` 的产物既喂仓储、又存草稿；`from_payload()` 能带
`before` 一起还原，所以草稿恢复后依然可以撤销。内存态 = 落盘态 = 提交态，
不需要三套转换。

角色名：编辑态叫 `editStatus` 而不是 `status` —— 业务表几乎一定有一列叫 status
（工单状态、订单状态…），同名会让 `model.status` 撞车，一个读"编辑态"一个读"业务态"，
排查起来极难。

---

## 6. 异步层：`NovaTaskPool`

```python
pool = NovaTaskPool(database=db, max_threads=4)
pool.submit(run_in_uow(db, repo.apply_delta, payload, actor="zhang"),
            on_done=model.commitSucceeded,
            on_error=lambda e: win.toast(e.brief()))
```

三个已根治的坑（都是真实故障）：

**QRunnable 的 Python 对象会被提前回收。** `pool.start(runnable)` 后 C++ 只持有裸
指针，Python 包装引用计数归零就被 GC，工作线程随后访问 `self.signals` 时**崩在
C++ 层**（有时表现为 `0xc0000374` 堆损坏，极难定位）。池自己持有 `_live` 引用集合，
任务结束再释放。

**工作线程异常必须自己接。** 见 §2.3。

**线程复用会带上上一轮的会话。** QThreadPool 的线程是复用的；上一轮开着事务没关，
下一轮会莫名拿到它（症状：别人的改动出现在自己事务里、`database is locked` 随机
出现）。所以任务收尾**必须**释放线程本地连接 —— `database` 注入后由池的 `_retire`
保证。

`run_in_uow(db, fn)` 把"需要事务的函数"包成零参可调用：**事务在工作线程内开启与
提交，GUI 线程自始至终不持有 uow** —— 这是"事务边界上移到仓储层"的最后一环。

---

## 7. 桥接层：`NovaEntityFacade`

```python
facade = NovaEntityFacade(
    db, repo, columns=("title", "done", "prio"), page_size=100,
    validator=NovaValidator([NovaField("title", str, required=True, max_length=80)]),
    actor="zhang", scope="taskboard", pending_store=store,
)
engine.rootContext().setContextProperty("facade", facade)
facade.bootstrap()
```

它只做四件事：接请求 → 校验 → 派给线程池 → 灌回模型。**不 import 驱动、不写 SQL、
不持有会话**。

三条状态纪律：

* **提交失败不清空 Delta。** 用户的 20 行改动不能因为一次唯一键冲突就蒸发；
  `busy` 复位、`errorRaised` 报错、改动原样留着重试。
* **提交中禁止重复提交。** `busy` 守卫挡住连点，也避免同一份 Delta 提交两次。
* **每个 Slot 自己收口。** 全局钩子救不回界面状态（按钮卡 loading、脏标记不消失）。

入口校验分两个严格度：`validate(payload)` 整表校验（提交前，必填缺失即失败）；
`check_value(key, value)` 单字段校验（`setField` 用，只卡类型/枚举/范围/长度）。
后者不卡必填 —— 否则用户删掉一个字符想重输时会被当场判非法。错误码结构化
（`required` / `type` / `choices` / `min` / `max` / `length`），调用方按码分流，
不必 match 中文文案。

---

## 8. 运行期安全：`install_crash_guard`

```python
guard = install_crash_guard(log_dir="logs", app_name="myapp")   # 必须在 QApplication 之前
app = QApplication(sys.argv)
...
print(diagnostics())        # 用户报障时的一键环境快照
```

三钩子（sys / threading / Qt）汇入同一个滚动日志；`on_error` 回调可弹提示；
`diagnostics()` 给出 Python / PySide6 / 平台 / PID 快照。

顺序很重要：`sys.excepthook` 必须在 `QApplication` 创建**之前**装 —— 启动阶段的
异常同样走它，而启动期恰恰是环境问题最集中的时候。

---

## 9. FireDAC 五哲学的落点

| FireDAC | 本栈落地 | 代码位置 |
|---|---|---|
| CachedUpdates | 模型层 Delta 三集合 + 字段级基线 | `models/delta.py` |
| ApplyUpdates / CancelUpdates | `commitAll()` / `cancelAll()`（纯内存逆操作，不查库） | `bridge/facade.py`、`models/record_model.py` |
| Array DML | 同列集合并 → 一次 `executemany` | `repositories/base.py` |
| BeginBatch / EndBatch | `beginInsertRows(start, start+n-1)` 批量插入 | `models/record_model.py` |
| Offline 公文包 | `NovaPendingStore`（Delta 落 `orbit_pending_changes`） | `db/pending.py` |
| 松散多层架构 | 七包单向依赖 + AST 守卫 | `tests/test_enterprise_layering.py` |

刻意**不做**的：CRDT 多端合并。它的复杂度只有在"多设备离线并发编辑同一行"时才
换得回成本，而本栈的默认路径是"本地 SQLite 主库 + Delta 暂存 + 手动/自动提交"。
需要时在外层接同步引擎即可，不必让所有人付这份复杂度。

---

## 10. 性能口径（实测）

环境：Windows / SQLite 3.53 / Python 3.14 / WAL / `synchronous=NORMAL`。

| 场景 | 结果 |
|---|---|
| 10 万行批量导入（`executemany` + 单事务） | 175 ms |
| 首屏 100 行分页（`COUNT` + `LIMIT/OFFSET`） | 0.35 ms |
| 第 90,000 行分页 | 1.88 ms |
| 100 行字段级批量提交（单事务 + `executemany`） | 0.32 ms |
| 界面单行刷新 | 只 emit 一行 `dataChanged`（不 reset、不重排） |

说明口径：分页用 `LIMIT/OFFSET`，十万级足够；千万级需要键集分页
（`WHERE id < :last ORDER BY id DESC`），那属于另一档需求，本版不做。

---

## 11. 五分钟接入

```bash
pip install pyside-orbit            # 纯 SQLite 路径，零第三方依赖
# 需要 PostgreSQL / MySQL 时：
pip install "pyside-orbit[db]"
```

```python
# 1) 建库 + 迁移
db = NovaDatabase.sqlite("data/app.db")
db.migrate([NovaMigration(1, "建任务表", statements=[DDL])])

# 2) 仓储（可选审计）
audit = NovaAuditRepository(db).ensure()
repo = NovaRepository(db, "task", columns=("title", "done"), audit=audit,
                      default_order="id DESC")

# 3) 门面（可选校验 / 草稿）
facade = NovaEntityFacade(db, repo, columns=("title", "done"), page_size=100,
                          validator=NovaValidator([NovaField("title", str, required=True)]),
                          actor="me", scope="taskboard",
                          pending_store=NovaPendingStore(db))
engine.rootContext().setContextProperty("facade", facade)
facade.bootstrap()
```

```qml
ListView {
    model: facade.records
    delegate: Item {
        required property int editStatus     // 0 正常 / 1 新增 / 2 修改 / 3 删除
        required property string rowKey
        required property string title
    }
}
Button { text: "保存全部 (" + facade.dirtyCount + ")"; onClicked: facade.commitAll() }
Button { text: "撤销改动"; enabled: facade.dirty; onClicked: facade.cancelAll() }
```

完整可运行示例：`examples/enterprise/taskboard/`（800 条工单、50 条一页、
三态标记、审计、草稿、三象主题切换）。

---

## 12. 分层铁律与守卫

| 包 | 允许依赖的内部包 |
|---|---|
| `db` | 无 |
| `repositories` | `db` |
| `models` | 无（只依赖 PySide6，可单独拿去用） |
| `workers` | `db` |
| `bridge` | `db` / `models` / `repositories` / `workers` |
| `runtime` | 无 |

另外三条：

* `sqlite3` 只许出现在 `db/`；
* `sqlalchemy` 只许出现在 `db/sqlalchemy_driver.py`，且必须**函数内懒导入**
  （否则缺包时整个库 import 就炸）；
* 连接串字面量只许出现在 `db/config.py`（连文档字符串里的示例 URL 也算泄漏源
  —— 它会让"改一处"变成"改很多处"）。

这些都由 `tests/test_enterprise_layering.py` 用 AST 静态扫描，越过即失败。
**这就是"组件库为什么不平铺"的答案**：平铺的目录只能靠人记规范，分层的目录能被
机器验证。

---

## 13. 验收清单

| 项 | 判据 |
|---|---|
| 单元测试 | `pytest tests` — 159 passed（新增 119 项覆盖六层） |
| 架构守卫 | `test_enterprise_layering` 全绿（AST 静态扫描，越层即 FAIL） |
| 静态检查 | 新增代码 `ruff check` 全净（存量不修） |
| 演示 | `verify_offscreen.py` — 6/6 PASS，0 条坏 Qt 消息 |
| 出图 | 深空 / 亮色双主题各一张，逐张目视核对 |
| 配色一致 | 图里轨道/滑块像素 == 控件当下 `trackColor`/`thumbColor`，且两档主题轨道色不同 |
| 账实 | 提交后库行数、新增行、改动落库值、审计条数与界面脏标记五方对账 |

> 「出图」这一行原来只靠人眼。T64 收尾时正是靠放大截图发现了**抓图抢跑**：
> `processEvents` 空转不推进时间，`Behavior on color`（160ms）没走完就抓，
> 分段条轨道残留上一个主题的底色、滑块停在过渡中间值 —— 图看着像配色缺陷，
> 实为自检脚本的时序 bug。修法：真事件循环 `settle()` 等动画收尾 +
> `grabToImage().ready` 真等（3s 兜底），并把「像素==属性」写成判据，
> 顺带锁住「主题切换真的落到了控件上」。
