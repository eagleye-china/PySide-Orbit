// src/pyside_orbit/qml/Nova/Orbit/LayoutShell/NovaKiosk.qml
// NovaKiosk 通用 Kiosk 一体机壳：品牌区 + 角色栏 + 页面舞台 + 告警区 + 状态栏 + 人工闸门 + 浮层
// 组合态（宪法第 9 章 CC-1~CC-8）：根内 _ 私有 readonly 声明唯一组合上下文，全槽共享；
//   相邻边界只有一条 NovaSeparator；身份装饰一律抽象几何（递进角色楔 / 三态联锁点 /
//   告警刻线 / 页轨刻度 / 方章折角 / 单色系发丝），不仿交互控件、不同屏撞色；折叠锚链恒定。
// 用法：向 brandSlot/roleBarSlot/pageSlot/alarmSlot/statusSlot/gateSlot/overlaySlot 注入业务内容；
//   Shell 只托管布局与折叠意图，不含来源白名单、双人确认、下位机联锁、断连冻结等安全语义，
//   不含 ZeroMQ / Modbus / OPC UA 数据面、500 槽模拟、SQLite 审计等业务语义。
// 治理边界（封版法源）：安全闸门判定 / 数据面 / 审计 / 具体场景文案全由业务槽位注入；
//   Shell 仅以 gateSlot 预留确认闸门呈现位，只 emit 意图，绝不自动执行、绝不直控下位机。
// a11y: decorative —— 布局/装饰容器，故意不挂 Accessible.*（避免屏读器噪声）；语义由注入内容承担
pragma ComponentBehavior: Bound
import QtQuick
import Nova.Controls
import Nova.Services
import Nova.Design

Item {
    id: root
    LayoutMirroring.enabled: NovaTheme.isRtl

    // ── 七个槽位（第 4 章 alias 机制；业务内容全部由宿主注入）──
    property alias brandSlot: _brand.data
    property alias roleBarSlot: _roleBar.data
    property alias pageSlot: _page.content
    property alias alarmSlot: _alarm.content
    property alias statusSlot: _status.data
    property alias gateSlot: _gate.data
    property alias overlaySlot: _overlay.data

    // ── 配置属性（默认值来自令牌，进冻结面）──
    property string kioskMode: "kiosk"
    property var roleList: ["operator", "supervisor", "maintainer"]
    property string defaultPage: "overview"
    property int safeArea: 0
    property real alarmSize: 300
    property real statusHeight: 56
    property real brandHeight: 64
    property int breakpoint: 1100
    property bool showBrand: true
    property bool showRoleBar: true
    property bool showAlarm: true
    property bool showStatus: true
    property bool alarmCollapsed: false
    property bool bordered: true

    // ── 受控契约：只 emit，不自写宿主状态 ──
    signal roleRequested(string role)
    signal pageRequested(string page)
    signal commandIntent(string id, string action, bool confirmed)
    signal ackRequested(string alarmId)
    signal freezeRequested()
    function requestRole(role) { root.roleRequested(role) }
    function requestPage(page) { root.pageRequested(page) }
    function emitCommand(id, action, confirmed) { root.commandIntent(id, action, confirmed) }
    function requestAck(alarmId) { root.ackRequested(alarmId) }
    function requestFreeze() { root.freezeRequested() }

    readonly property bool belowBreakpoint: width > 0 && width < root.breakpoint

    implicitWidth: 1440
    implicitHeight: 900

    // 非法入参钳制（宪法第 7 章第 1 条）：极端值下几何有限非负
    readonly property real _alarmW: Math.max(200, Math.min(root.alarmSize, width / 3 || root.alarmSize))
    readonly property int _statusH: Math.max(24, Math.min(root.statusHeight, 240))
    readonly property int _brandH: Math.max(24, Math.min(root.brandHeight, 240))
    readonly property int _safe: Math.max(0, Math.min(root.safeArea, 96))

    // ── 组合上下文 CC-1：全槽唯一密度 / 层级 / 动效 / 品牌色基准 ──
    readonly property real _unit: NovaTheme.spacingS
    readonly property real _gap: root._unit * 2
    readonly property int _dur: NovaMotion.duration(NovaMotion.transitionDuration)
    readonly property int _ease: NovaMotion.easingStandard
    readonly property color _divider: NovaTheme.outline
    readonly property color _railBg: NovaTheme.surfaceAlt
    readonly property color _panel: NovaTheme.surface
    // 应用身份图标（qrc:/icons/app-kiosk.svg；私有 _ 前缀不进冻结面，decorative）
    readonly property url _appIcon: "qrc:/icons/app-kiosk"
    // ── 专属主题 · 紫罗兰（色相 312°，偏移 +0.2194 ≈ +79°；CC-3 组件内单色相）──
    // 通用 Kiosk · 沉稳醒目的紫罗兰；色相随 setBrand 漂移，饱和/明度系数独立定制
    // _signatureOn：true=专属色相（默认）/ false=回归全局品牌蓝（亮色态）；私有令牌不进冻结面
    property bool _signatureOn: true
    readonly property real _themeHue: root._signatureOn
        ? (NovaTheme.primary.hsvHue + 0.2194 + 1) % 1
        : NovaTheme.primary.hsvHue
    readonly property color _accent: Qt.hsva(root._themeHue,
        Math.min(1, NovaTheme.primary.hsvSaturation * 0.95),
        Math.min(1, NovaTheme.primary.hsvValue * (NovaTheme.isDark ? 1.22 : 1)), 1)
    readonly property color _ink: root._accent
    readonly property color _inkSoft: Qt.lighter(root._accent, 1.35)
    // ── Aurora Core · 极光核辉光（同色相提亮 + 中性白芯；只用于身份焦点小面积点缀）──
    readonly property color _glow: Qt.hsva(root._themeHue,
        Math.min(1, NovaTheme.primary.hsvSaturation * 0.72),
        Math.min(1, NovaTheme.primary.hsvValue * (NovaTheme.isDark ? 1.5 : 1.25)), 1)

    Rectangle { anchors.fill: parent; color: NovaTheme.page }
    NovaIcon {
        id: _appBadge
        objectName: "_appBadge"
        icon: "img:" + root._appIcon
        size: root._unit * 4
        monochrome: false
        anchors {
            top: parent.top; left: parent.left
            topMargin: root._unit + root._safe; leftMargin: root._unit + root._safe
        }
        opacity: 0.9
        z: NovaTheme.zMarginals
    }

    // ── 1. 品牌栏（身份 · 版本水印；品牌语义由 brandSlot 注入）──
    Item {
        id: _brandBar
        anchors {
            top: parent.top; left: parent.left; right: parent.right
            topMargin: root._safe
        }
        height: root.showBrand ? root._brandH : 0
        clip: true
        z: NovaTheme.zMarginals
        Behavior on height { NumberAnimation { duration: root._dur; easing.type: root._ease } }

        NovaHeader {
            id: _brand
            anchors { top: parent.top; left: parent.left; right: parent.right }
            height: root._brandH
            tint: root._panel
        }
        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 1
            color: root._divider
            z: NovaTheme.zMarginals
        }
        // 身份 A-1：三级递进楔形条（三角色分权收敛到当前角色；纯几何，不仿 tab / 按钮）
        // a11y: decorative
        Item {
            anchors {
                left: parent.left; bottom: parent.bottom
                leftMargin: root._gap; bottomMargin: root._unit
            }
            width: 56; height: 10
            z: NovaTheme.zMarginals
            Rectangle { x: 0;  y: 7; width: 22; height: 3;  color: root._ink;     opacity: 0.9 }
            Rectangle { x: 25; y: 4; width: 16; height: 6;  color: root._inkSoft; opacity: 0.9 }
            Rectangle { x: 44; y: 0; width: 12; height: 10; color: root._ink;     opacity: 0.9 }
        }
    }

    // ── 2. 角色栏（左竖栏；三角色切换语义由 roleBarSlot 注入）──
    Rectangle {
        id: _roleWrap
        anchors {
            top: _brandBar.bottom; bottom: _statusBar.top; left: parent.left
        }
        width: root.showRoleBar && !root.belowBreakpoint ? root._unit * 9 : 0
        color: root._railBg
        clip: true
        visible: width > 0
        Behavior on width { NumberAnimation { duration: root._dur; easing.type: root._ease } }
        Item { id: _roleBar; anchors.fill: parent }

        // 身份 A-2（抽象几何）：三角色分权刻点 + 列尾联锁环
        // a11y: decorative
        Item {
            anchors.fill: parent
            z: NovaTheme.zMarginals
            Column {
                anchors { top: parent.top; topMargin: root._gap; left: parent.left; leftMargin: root._gap }
                spacing: 6
                Repeater {
                    model: 3
                    Rectangle {
                        required property int index
                        width: index === 0 ? 8 : 5; height: 3; radius: 1
                        color: index === 0 ? root._ink : root._inkSoft
                        opacity: 0.9
                    }
                }
            }
            Rectangle {
                anchors {
                    bottom: parent.bottom; left: parent.left
                    bottomMargin: root._gap; leftMargin: root._gap
                }
                width: 10; height: 10; radius: 5
                color: "transparent"
                border { width: 1; color: root._ink }
                opacity: 0.9
                Rectangle { anchors.centerIn: parent; width: 4; height: 4; radius: 2; color: root._glow }
            }
        }
    }

    NovaSeparator {
        id: _roleSep
        anchors {
            top: _brandBar.bottom; bottom: _statusBar.top; left: _roleWrap.right
        }
        vertical: true
        visible: root.bordered && _roleWrap.width > 0
        z: NovaTheme.zMarginals
    }

    // ── 3. 页面舞台（页内导航主内容；业务页由 pageSlot 注入）──
    Item {
        id: _center
        anchors {
            top: _brandBar.bottom; bottom: _statusBar.top
            left: _roleWrap.right; right: _alarmWrap.left
        }
        NovaPage {
            id: _page
            anchors.fill: parent
            padding: root._gap
        }
        // 身份 B-1：页轨刻度（右上角标，中央完全留给业务注入；纯几何，不仿进度条）
        // a11y: decorative
        Item {
            anchors { top: _page.top; right: _page.right; topMargin: root._gap; rightMargin: root._gap }
            width: 48; height: 12
            z: NovaTheme.zMarginals
            Repeater {
                model: 6
                Rectangle {
                    required property int index
                    x: index * 8
                    y: index % 2 === 0 ? 2 : 5
                    width: 2; height: index % 2 === 0 ? 8 : 5
                    color: index === 0 ? root._ink : root._inkSoft
                    opacity: 0.9
                }
            }
        }
    }

    NovaSeparator {
        id: _alarmSep
        anchors {
            top: _brandBar.bottom; bottom: _statusBar.top; right: _alarmWrap.left
        }
        vertical: true
        visible: root.bordered && _alarmWrap.width > 0
        z: NovaTheme.zMarginals
    }

    // ── 4. 告警栏（右竖栏；三级告警 / 人工 ack 由 alarmSlot 注入）──
    Rectangle {
        id: _alarmWrap
        anchors {
            top: _brandBar.bottom; bottom: _statusBar.top; right: parent.right
        }
        width: (root.showAlarm && !root.alarmCollapsed && !root.belowBreakpoint)
               ? root._alarmW : 0
        color: root._railBg
        clip: true
        visible: width > 0
        Behavior on width { NumberAnimation { duration: root._dur; easing.type: root._ease } }
        NovaPage {
            id: _alarm
            anchors.fill: parent
            padding: root._gap
        }
        // 身份 C-1：三级告警刻线（右上角标，不仿状态灯组）
        // a11y: decorative
        Item {
            anchors { top: _alarm.top; right: _alarm.right; topMargin: root._gap; rightMargin: root._gap }
            width: 26; height: 20
            z: NovaTheme.zMarginals
            Rectangle { x: 0; y: 0;  width: 24; height: 2; color: root._ink;     opacity: 0.9 }
            Rectangle { x: 0; y: 8;  width: 16; height: 2; color: root._inkSoft; opacity: 0.9 }
            Rectangle { x: 0; y: 16; width: 8;  height: 2; color: root._divider; opacity: 0.9 }
        }
    }

    // ── 5. 状态栏（连接态 / 时间戳 / 联锁态由 statusSlot 注入）──
    Item {
        id: _statusBar
        anchors { bottom: parent.bottom; left: parent.left; right: parent.right }
        height: root.showStatus ? root._statusH : 0
        clip: true
        z: NovaTheme.zMarginals
        Behavior on height { NumberAnimation { duration: root._dur; easing.type: root._ease } }

        NovaFooter {
            id: _status
            anchors { top: parent.top; left: parent.left; right: parent.right }
            height: root._statusH
            tint: root._panel
        }
        Rectangle {
            anchors { left: parent.left; right: parent.right; top: parent.top }
            height: 1
            color: root._divider
            z: NovaTheme.zMarginals
        }
        // 身份 B-2：三态联锁点（连接 / 联锁 / 冻结，纯几何，不仿状态灯组）
        // a11y: decorative
        Item {
            anchors { left: parent.left; leftMargin: root._gap; top: parent.top; topMargin: root._unit }
            width: 54; height: 10
            z: NovaTheme.zMarginals
            Rectangle { x: 0;  y: 3; width: 6; height: 6; radius: 3; color: root._ink;     opacity: 0.9 }
            Rectangle { x: 22; y: 3; width: 6; height: 6; radius: 3; color: root._inkSoft; opacity: 0.9 }
            Rectangle { x: 44; y: 3; width: 6; height: 6; radius: 3; color: root._divider; opacity: 0.9 }
        }
    }

    // ── 6. 人工闸门浮层（确认闸门呈现位；业务注入须为透明 Item）──
    Item {
        id: _gate
        anchors.fill: parent
        z: NovaTheme.zFixedDrawer
    }

    // ── 7. 通用浮层（弹窗 / 抽屉 / 系统提示；业务注入须为透明 Item）──
    Item {
        id: _overlay
        anchors.fill: parent
        z: NovaTheme.zFixedDrawer + 1
    }

    // 顶层品牌签名：2px 单色系递进发丝线（CC-3）
    // a11y: decorative
    Rectangle {
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: 2
        z: NovaTheme.zMarginals
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0.0; color: root._ink }
            GradientStop { position: 0.5; color: root._inkSoft }
            GradientStop { position: 1.0; color: root._ink }
        }
        opacity: 0.9
    }
}
