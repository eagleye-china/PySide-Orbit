# examples/enterprise/taskboard/verify_offscreen.py
"""工单台 demo · 离屏真机自检（供手工验收与门禁复核，不属于 pytest）。

运行::

    QT_QPA_PLATFORM=offscreen python examples/enterprise/taskboard/verify_offscreen.py

判据：
  1. 真实 ``QQmlApplicationEngine`` 加载 ``main.qml``，有根对象；
  2. 首屏 50 行由线程池异步灌入（``board.loaded == 50``）；
  3. 改值 / 新增 / 删除三态在模型里成立，且提交后库里账实相符；
  4. Qt 消息流里没有 QML 级错误（``TypeError`` / ``is not defined`` / ``Unable to assign``）；
  5. 出两张图（深空 / 亮色）供人工比对；
  6. 三象配色一致：图里轨道/滑块像素 == 控件当下 ``trackColor``/``thumbColor``，
     且两档主题的轨道色确实不同（锁住「抓图抢跑」与「主题切换没落到控件」）。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QT_QPA_FONTDIR", "C:/Windows/Fonts")
# Windows offscreen 下 QWindowsTheme 会尝试打开原生主题，既刷告警又把控件画坏；
# 强制 Basic 自绘样式（与 datagrid_demo 同一处理，见 README §7）。
os.environ.setdefault("QT_QUICK_CONTROLS_STYLE", "Basic")

DEMO_DIR = Path(__file__).resolve().parent
REPO_ROOT = next(p for p in (DEMO_DIR, *DEMO_DIR.parents)
                 if (p / "src" / "pyside_orbit" / "qml" / "Nova" / "Orbit").is_dir())
for _p in (REPO_ROOT / "src", DEMO_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import run as demo  # noqa: E402
from PySide6.QtCore import QEventLoop, QTimer, qInstallMessageHandler  # noqa: E402
from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlApplicationEngine  # noqa: E402

from pyside_orbit import init_orbit  # noqa: E402

SHOT_DEEP = DEMO_DIR / "taskboard_deepspace.png"
SHOT_LIGHT = DEMO_DIR / "taskboard_light.png"

MESSAGES: list[str] = []
BAD: list[str] = []

BAD_MARKERS = ("TypeError", "ReferenceError", "is not defined", "Unable to assign",
               "Cannot assign", "Non-existent attached object", "undefined is not")


def settle(app, ms: int = 400) -> None:  # noqa: ANN001 - QGuiApplication
    """真等 ms 毫秒（不是空转 processEvents）。

    ``processEvents`` 只把队列里的消息排干，**不推进时间**，于是所有
    ``NumberAnimation`` / ``ColorAnimation`` 都停在第一帧。主题切换时
    ``Behavior on color``（160ms）未走完就抓图 ⇒ 分段条轨道还是上一个主题的
    底色、滑块也是过渡中间值 —— 图看着像「亮色主题下轨道发灰、滑块偏紫」的
    配色缺陷，其实是抓图抢跑。这里起一个真事件循环等动画收尾。
    """
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def _handler(msg_type, context, message) -> None:  # noqa: ANN001 - Qt 回调签名
    text = str(message)
    MESSAGES.append(text)
    if any(marker in text for marker in BAD_MARKERS):
        BAD.append(text)


def main() -> int:
    qInstallMessageHandler(_handler)
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)

    tmp = Path(tempfile.mkdtemp(prefix="taskboard-verify-"))
    db = demo.open_database(tmp / "verify.db", reset=True)
    demo.seed(db, 800, demo.DEFAULT_SEED)
    facade, pool, _store = demo.build_board(db)
    stats = demo.BoardStats(facade)

    engine = QQmlApplicationEngine()
    init_orbit(engine)
    ctx = engine.rootContext()
    ctx.setContextProperty("board", facade)
    ctx.setContextProperty("boardStats", stats)
    app._orbit_keep_alive = (facade, stats, pool, db)

    engine.load(str(DEMO_DIR / "main.qml"))
    roots = engine.rootObjects()
    if not roots:
        print("FAIL 无根对象")
        for m in MESSAGES[:10]:
            print("   !", m.replace("\n", " ")[:200])
        return 1
    win = roots[0]

    facade.bootstrap()
    for _ in range(2000):
        app.processEvents()
        if facade.loaded >= demo.PAGE_SIZE:
            break
    ok_page = facade.loaded == demo.PAGE_SIZE
    print(f"{'PASS' if ok_page else 'FAIL'} 首屏分页 {facade.loaded}/{demo.PAGE_SIZE}"
          f"（total={facade.total}）")

    # 三态：改一行 / 新增一行 / 删一行
    facade.setField(0, "priority", 2)
    facade.setField(1, "owner", "调试员")
    added = facade.appendRow({"ticket": "WO-VERIFY-1", "title": "验收新增", "owner": "小诺",
                              "priority": 1, "status": 0})
    facade.removeRow(2)
    ok_delta = (facade.dirtyCount == 4 and added > 0
                and facade.records.statusOf(added) == 1
                and facade.records.statusOf(2) == 3)
    print(f"{'PASS' if ok_delta else 'FAIL'} 未提交改动 dirty={facade.dirtyCount}"
          f"（新增 {facade.records.statusOf(added)} / 删除 {facade.records.statusOf(2)}）")

    # 等主题切换的 ColorAnimation 走完（160ms）+ 首屏行入场，再抓图。
    settle(app, 400)

    # ApplicationWindow 的 C++ 类型未导出，rootObjects() 回落到 QWindow 包装，
    # 上面没有 grabWindow()。改走 contentItem.grabToImage()（QQuickItem 的正路）。
    # 必须先 import QQuickItem 让 shiboken 注册 QQuickItem* 的转换器，否则
    # property("contentItem") 会抛 "Can't find converter for 'QQuickItem*'"。
    from PySide6.QtCore import QObject, QPointF  # noqa: F401
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtQuick import QQuickItem  # noqa: F401

    content = win.property("contentItem")

    def grab(path: Path) -> None:
        # grabToImage 是异步的：渲染线程做完才发 ready。原来用「空转
        # processEvents N 次」等它，等于用 CPU 圈数赌渲染耗时；改成真事件
        # 循环等 ready（3s 兜底），既不会抢跑也不会无限等。
        result = content.grabToImage()
        saved: list[bool] = []
        loop = QEventLoop()
        result.ready.connect(lambda: saved.append(result.saveToFile(str(path))))
        result.ready.connect(loop.quit)
        QTimer.singleShot(3000, loop.quit)
        loop.exec()
        if not saved or not saved[0]:
            raise SystemExit(f"抓图失败：{path}")

    # 「三象」配色一致性：图里画出来的轨道/滑块颜色，必须等于控件当下的
    # trackColor / thumbColor。这条判据锁两件事：① 主题切换真的落到控件上
    # （不是只改了窗口底色）；② 抓图没抢在 ColorAnimation 前面 —— 抢跑时
    # 轨道会是上一个主题的底色（实测过：深色图里轨道发灰、滑块偏紫）。
    seg = win.findChild(QObject, "themeSegmented")

    def _near(a: QColor, b: QColor, tol: int = 6) -> bool:
        return (abs(a.red() - b.red()) <= tol and abs(a.green() - b.green()) <= tol
                and abs(a.blue() - b.blue()) <= tol)

    def seg_painted(path: Path) -> tuple[QColor, QColor]:
        img = QImage(str(path))
        count = max(1, int(seg.property("_count")))
        index = int(seg.property("_index"))
        seg_w = (seg.width() - 6) / count
        # 轨道取样点：挑一段没被滑块盖住的位置（滑块只盖选中的那段），
        # 且落在段内 18% 处 —— 文字居中、两端是胶囊圆角与描边，正中与贴边
        # 都会采到文字/描边的抗锯齿像素（实测采到过 #7b7d87）。
        far = count - 1 if index != count - 1 else 0
        track_pt = seg.mapToItem(content, QPointF(3 + far * seg_w + seg_w * 0.18,
                                                  seg.height() / 2))
        # 滑块取样点：靠左内缘，避开居中文字
        thumb_pt = seg.mapToItem(content, QPointF(3 + index * seg_w + 5,
                                                  seg.height() / 2))
        track = img.pixelColor(int(track_pt.x()), int(track_pt.y()))
        thumb = img.pixelColor(int(thumb_pt.x()), int(thumb_pt.y()))
        return track, thumb

    def check_theme(path: Path, mode: str) -> tuple[bool, str, QColor, QColor]:
        if seg is None:
            return False, "找不到 themeSegmented", QColor(), QColor()
        track, thumb = seg_painted(path)
        want_track, want_thumb = seg.property("trackColor"), seg.property("thumbColor")
        ok = _near(track, want_track) and _near(thumb, want_thumb)
        return ok, (f"{mode}: 轨道 {track.name()} vs {want_track.name()} · "
                    f"滑块 {thumb.name()} vs {want_thumb.name()}"), track, thumb

    grab(SHOT_DEEP)
    ok_seg_deep, seg_deep_txt, deep_track, _ = check_theme(SHOT_DEEP, "深空")
    win.setProperty("themeMode", "light")
    settle(app, 400)
    grab(SHOT_LIGHT)
    ok_seg_light, seg_light_txt, light_track, _ = check_theme(SHOT_LIGHT, "亮色")
    print(f"PASS 出图 {SHOT_DEEP.name} / {SHOT_LIGHT.name}")
    # 两档主题的轨道色必须真的不同：否则「像素==控件属性」可以靠两边一起错来蒙过
    ok_switch = deep_track != light_track
    print(f"{'PASS' if ok_seg_deep and ok_seg_light and ok_switch else 'FAIL'} 三象配色一致"
          f"（切换生效={ok_switch}）")
    print(f"   · {seg_deep_txt}")
    print(f"   · {seg_light_txt}")

    # 提交并在库里对账
    facade.commitAll()
    for _ in range(2000):
        app.processEvents()
        if not facade.busy and facade.dirtyCount == 0:
            break
    # 账要算清：新增 1 条、删除 1 条 → 总数仍是 800，但内容变了
    rows = db.scalar("SELECT COUNT(*) FROM work_order")
    new_row = db.scalar("SELECT COUNT(*) FROM work_order WHERE ticket='WO-VERIFY-1'")
    # 改过的那一行要真的落库：表里 WO-000800 的 priority 应变成 2
    prio = db.scalar("SELECT priority FROM work_order WHERE ticket='WO-000800'")
    audit = db.scalar("SELECT COUNT(*) FROM orbit_audit_log")
    ok_commit = (facade.dirtyCount == 0 and rows == 800 and new_row == 1
                 and prio == 2 and audit >= 4)
    print(f"{'PASS' if ok_commit else 'FAIL'} 提交落库 rows={rows} 新增={new_row}"
          f" 改动落库 priority={prio} audit={audit} dirty={facade.dirtyCount}")

    ok_theme = ok_seg_deep and ok_seg_light and ok_switch
    ok_msgs = not BAD
    print(f"{'PASS' if ok_msgs else 'FAIL'} Qt 消息流 {len(MESSAGES)} 条 / 坏消息 {len(BAD)}")
    for bad in BAD[:5]:
        print("   !", bad.replace("\n", " ")[:160])

    facade.shutdown()
    pool.shutdown(1000)
    db.close()
    verdict = all((ok_page, ok_delta, ok_commit, ok_theme, ok_msgs))
    print("\n" + ("ALL PASS" if verdict else "HAS FAILURES"))
    return 0 if verdict else 1


if __name__ == "__main__":
    raise SystemExit(main())
