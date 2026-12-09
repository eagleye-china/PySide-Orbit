// src/pyside_orbit/qml/Nova/Orbit/LayoutShell/NovaSmart.qml
// NovaSmart 卓越智慧工厂 · 认知底座舞台壳：愿景区 + 全局视界带 + 能力域导航 + 主舞台 + 证据带 + 基座带 + 人在回路闸门
// 法源《智慧工厂：从自动化孤岛到自主运行》（小诺著 · 旗舰版 v1.0.0）：卷首六条主线 / 五个问题 / 闭环主线
// （感知—诊断—预测—决策—受控执行）/ L1–L5 成熟度 / 自主运行与人机共生 / 可证伪·可降级·可审计。
// 壳只托管中性几何与意图转发：七槽内容、能力域、视图、指标、证据、状态、闸门判定全由宿主注入；
// 不含任何具体 HMI 工作台信息（告警分级 / 角色权限 / 写操作 / 联锁 / 断连 / 工艺点位 / 行业产线 / 数据面协议）。
// 组合态（宪法第 9 章 CC-1~CC-8）：根内 _ 私有 readonly 声明唯一组合上下文，全槽共享；
//   相邻边界只有一条 NovaSeparator；身份装饰一律抽象几何（六主线递进楔 / 五问刻度 / L1–L5 成熟度阶梯 /
//   闭环五环 / 认知底座环 / 三原则点 / 单色系发丝），不仿交互控件、不同屏撞色、不承载状态语义；折叠锚链恒定。
// a11y: decorative —— 布局/装饰容器，故意不挂 Accessible.*（避免屏读器噪声）；语义由注入内容承担
pragma ComponentBehavior: Bound
import QtQuick
import Nova.Controls
import Nova.Services
import Nova.Design

Item {
    id: root
    LayoutMirroring.enabled: NovaTheme.isRtl

    // ── 七个槽位（中性几何分区；业务内容全部由宿主注入，壳不预设）──
    property alias brandSlot: _brand.data                    // 愿景 / 身份区
    property alias horizonSlot: _horizonContent.content     // 全局视界带（同口径全景位）
    property alias navSlot: _nav.data                        // 能力域 / 主线导航
    property alias stageSlot: _stage.content                 // 主舞台（闭环呈现位）
    property alias detailSlot: _detail.content               // 证据 / 溯源带
    property alias statusSlot: _status.data                  // 基座状态带
    property alias gateSlot: _gate.data                      // 人在回路闸门（人工审批 / 否决位）

    // ── 配置属性（纯布局几何，默认值来自令牌；进冻结面）──
    property string layoutMode: "balanced"       // balanced / focus / panorama —— 仅几何密度档位，不预设终端形态
    property var domains: []                      // 能力域占位，默认空：壳不预设任何业务域
    property string defaultLane: "overview"      // 初始泳道 / 焦点，中性
    property int safeArea: 0
    property real horizonHeight: 88
    property real statusHeight: 56
    property real brandHeight: 64
    property real navWidth: 200
    property real detailWidth: 320
    property int breakpoint: 1180
    property bool showBrand: true
    property bool showHorizon: true
    property bool showNav: true
    property bool showDetail: true
    property bool showStatus: true
    property bool horizonCollapsed: false
    property bool bordered: true
    property bool signatureDark: true             // 壳专属签名暗色态（约定 3），只影响身份装饰辉光系数

    // ── 受控契约：只 emit 意图，不自写宿主状态、不执行动作 ──
    signal laneRequested(string lane)                              // 切换能力域 / 主线
    signal viewRequested(string view)                              // 切换视图 / 焦点
    signal actionIntent(string key, string kind, bool confirmed)   // 通用动作意图；confirmed = 人在回路已确认
    signal reviewRequested(string key)                             // 复核 / 确认意图（闭环可审计）
    signal suspendRequested()                                      // 挂起 / 降级意图（可降级）
    signal exportRequested(string scope)                           // 统一导出 / 交付意图
    function requestLane(lane) { root.laneRequested(lane) }
    function requestView(view) { root.viewRequested(view) }
    function emitAction(key, kind, confirmed) { root.actionIntent(key, kind, confirmed) }
    function requestReview(key) { root.reviewRequested(key) }
    function requestSuspend() { root.suspendRequested() }
    function requestExport(scope) { root.exportRequested(scope) }

    readonly property bool belowBreakpoint: width > 0 && width < root.breakpoint

    implicitWidth: 1600
    implicitHeight: 900

    // 非法入参钳制（宪法第 7 章第 1 条）：极端值下几何有限非负
    // 三个水平带按窗口高度比例钳制（母本 _navW 的 min(size, width/3 || size) 范式）：
    //   三带若各钳到绝对上限 240，brand+horizon+status+safe 会超过窗口高、把中间舞台的
    //   上下锚链压成负高度；按 1/5、1/6、1/5 比例后总和恒小于窗口高（720 下 144+120+144+96=504）。
    readonly property real _horizonH: Math.max(24, Math.min(root.horizonHeight, (height || 720) / 6))
    readonly property real _statusH: Math.max(24, Math.min(root.statusHeight, (height || 720) / 5))
    readonly property real _brandH: Math.max(24, Math.min(root.brandHeight, (height || 720) / 5))
    readonly property real _navW: Math.max(80, Math.min(root.navWidth, width / 3 || root.navWidth))
    readonly property real _detailW: Math.max(160, Math.min(root.detailWidth, width / 3 || root.detailWidth))
    readonly property int _safe: Math.max(0, Math.min(root.safeArea, 96))

    // ── 组合上下文 CC-1：全槽唯一密度 / 层级 / 动效 / 品牌色基准 ──
    readonly property real _unit: NovaTheme.spacingS
    readonly property real _gap: root._unit * 2
    readonly property int _dur: NovaMotion.duration(NovaMotion.transitionDuration)
    readonly property int _ease: NovaMotion.easingStandard
    readonly property color _divider: NovaTheme.outline
    readonly property color _railBg: NovaTheme.surfaceAlt
    readonly property color _panel: NovaTheme.surface
    // 应用身份图标（qrc:/icons/app-smart.svg；私有 _ 前缀不进冻结面，decorative）
    readonly property url _appIcon: "qrc:/icons/app-smart"
    // ── 专属主题 · 晨曦金（色相 40°，偏移 +0.4639 ≈ +167°；CC-3 组件内单色相）──
    // 取《智慧工厂》「让每一座工厂拥有可理解、可审计、可改进的认知底座」的晨光意象；
    // 与 Kiosk 紫罗兰 312° 形成「认知 / 值守」对照，色相与 catalog.SMART_HUE 账实相符。
    // 身份装饰色不承担状态语义：状态色一律由业务槽位消费 NovaTheme.negative/warning/positive。
    // _signatureOn：true=专属色相（默认）/ false=回归全局品牌蓝；私有令牌不进冻结面
    property bool _signatureOn: true
    readonly property real _themeHue: root._signatureOn
        ? (NovaTheme.primary.hsvHue + 0.4639 + 1) % 1
        : NovaTheme.primary.hsvHue
    readonly property color _accent: Qt.hsva(root._themeHue,
        Math.min(1, NovaTheme.primary.hsvSaturation * 0.95),
        Math.min(1, NovaTheme.primary.hsvValue * (NovaTheme.isDark ? 1.22 : 1)), 1)
    readonly property color _ink: root._accent
    readonly property color _inkSoft: Qt.lighter(root._accent, 1.35)
    // ── 认知核辉光（同色相提亮 + 中性白芯；只用于身份焦点小面积点缀）──
    readonly property color _glow: Qt.hsva(root._themeHue,
        Math.min(1, NovaTheme.primary.hsvSaturation * 0.72),
        Math.min(1, NovaTheme.primary.hsvValue * (root.signatureDark ? 1.5 : 1.25)), 1)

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

    // ── 1. 愿景 / 身份区（工厂愿景 / 版本水印由 brandSlot 注入）──
    Item {
        id: _brandBar
        anchors { top: parent.top; left: parent.left; right: parent.right; topMargin: root._safe }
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
        // 身份 A-1：六主线递进楔（著作「全书六条主线」；六段递增，纯几何，不仿 tab / 按钮）
        // a11y: decorative
        Item {
            anchors { left: parent.left; bottom: parent.bottom; leftMargin: root._gap; bottomMargin: root._unit }
            width: 84; height: 12
            z: NovaTheme.zMarginals
            Repeater {
                model: 6
                Rectangle {
                    required property int index
                    x: index * 14
                    y: 12 - (index + 1) * 2
                    width: 10; height: (index + 1) * 2
                    color: index % 2 === 0 ? root._ink : root._inkSoft
                    opacity: 0.9
                }
            }
        }
    }

    // ── 2. 全局视界带（同口径全景 / 价值可核对位由 horizonSlot 注入；壳不预设告警语义）──
    Item {
        id: _horizonBar
        anchors { top: _brandBar.bottom; left: parent.left; right: parent.right }
        height: (root.showHorizon && !root.horizonCollapsed) ? root._horizonH : 0
        clip: true
        // 与其他带同层（anchors 已分带、互不遮挡）；gateSlot 用 zFixedDrawer 在其上，保证人在回路强拦截
        z: NovaTheme.zMarginals
        Behavior on height { NumberAnimation { duration: root._dur; easing.type: root._ease } }

        Rectangle { anchors.fill: parent; color: root._railBg }
        NovaPage {
            id: _horizonContent
            anchors.fill: parent
            padding: root._gap
        }
        Rectangle {
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 1
            color: root._divider
            z: NovaTheme.zMarginals
        }
        // 身份 B-1：五问刻度（著作「数据可信 / 口径统一 / 边界清晰 / 闭环可审计 / 价值可核对」；纯几何）
        // a11y: decorative
        Item {
            anchors { left: parent.left; top: parent.top; leftMargin: root._gap; topMargin: root._unit }
            width: 52; height: 10
            z: NovaTheme.zMarginals
            Repeater {
                model: 5
                Rectangle {
                    required property int index
                    x: index * 10
                    y: 4
                    width: 5; height: 5; radius: 2.5
                    color: index === 0 ? root._ink : root._inkSoft
                    opacity: 0.9
                }
            }
        }
    }

    // ── 3. 能力域导航（左竖栏；六主线 / 能力域条目由 navSlot 注入）──
    Rectangle {
        id: _navWrap
        anchors { top: _horizonBar.bottom; bottom: _statusBar.top; left: parent.left }
        width: root.showNav && !root.belowBreakpoint ? root._navW : 0
        color: root._railBg
        clip: true
        visible: width > 0
        Behavior on width { NumberAnimation { duration: root._dur; easing.type: root._ease } }
        Item { id: _nav; anchors.fill: parent }

        // 身份 A-2：L1–L5 成熟度阶梯（著作「逐级不可跳级」；五级递升，纯几何）
        // a11y: decorative
        Item {
            anchors.fill: parent
            z: NovaTheme.zMarginals
            Column {
                anchors { top: parent.top; topMargin: root._gap; left: parent.left; leftMargin: root._gap }
                spacing: 4
                Repeater {
                    model: 5
                    Rectangle {
                        required property int index
                        width: 5 + index * 3; height: 3; radius: 1
                        color: index === 4 ? root._ink : root._inkSoft
                        opacity: 0.9
                    }
                }
            }
            // 认知底座方章：单点环（著作「语义层是唯一事实来源」）
            Rectangle {
                anchors { bottom: parent.bottom; left: parent.left; bottomMargin: root._gap; leftMargin: root._gap }
                width: 10; height: 10; radius: 5
                color: "transparent"
                border { width: 1; color: root._ink }
                opacity: 0.9
                Rectangle { anchors.centerIn: parent; width: 4; height: 4; radius: 2; color: root._glow }
            }
        }
    }

    NovaSeparator {
        id: _navSep
        anchors { top: _horizonBar.bottom; bottom: _statusBar.top; left: _navWrap.right }
        vertical: true
        visible: root.bordered && _navWrap.width > 0
        z: NovaTheme.zMarginals
    }

    // ── 4. 主舞台（闭环呈现位；业务页由 stageSlot 注入，中央完全留白）──
    Item {
        id: _center
        anchors {
            top: _horizonBar.bottom; bottom: _statusBar.top
            left: _navWrap.right; right: _detailWrap.left
        }
        NovaPage {
            id: _stage
            anchors.fill: parent
            padding: root._gap
        }
        // 身份 B-2：闭环五环刻度（著作「感知—诊断—预测—决策—受控执行」；纯几何，不仿进度条）
        // a11y: decorative
        Item {
            anchors { top: _stage.top; right: _stage.right; topMargin: root._gap; rightMargin: root._gap }
            width: 45; height: 12
            z: NovaTheme.zMarginals
            Repeater {
                model: 5
                Rectangle {
                    required property int index
                    x: index * 9
                    y: index % 2 === 0 ? 2 : 5
                    width: 3; height: index % 2 === 0 ? 8 : 5; radius: 1
                    color: index === 0 ? root._ink : root._inkSoft
                    opacity: 0.9
                }
            }
        }
    }

    NovaSeparator {
        id: _detailSep
        anchors { top: _horizonBar.bottom; bottom: _statusBar.top; right: _detailWrap.left }
        vertical: true
        visible: root.bordered && _detailWrap.width > 0
        z: NovaTheme.zMarginals
    }

    // ── 5. 证据 / 溯源带（右竖栏；依据 / 回评 / 溯源由 detailSlot 注入）──
    Rectangle {
        id: _detailWrap
        anchors { top: _horizonBar.bottom; bottom: _statusBar.top; right: parent.right }
        width: (root.showDetail && !root.belowBreakpoint) ? root._detailW : 0
        color: root._railBg
        clip: true
        visible: width > 0
        Behavior on width { NumberAnimation { duration: root._dur; easing.type: root._ease } }
        NovaPage {
            id: _detail
            anchors.fill: parent
            padding: root._gap
        }
        // 身份 C-1：证据环（著作「闭环可审计 / 全过程留痕」；纯几何，不仿仪表控件）
        // a11y: decorative
        Item {
            anchors { top: _detail.top; right: _detail.right; topMargin: root._gap; rightMargin: root._gap }
            width: 18; height: 18
            z: NovaTheme.zMarginals
            Rectangle {
                anchors.fill: parent
                radius: 9
                color: "transparent"
                border { width: 1; color: root._ink }
                opacity: 0.9
            }
            Rectangle { anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: root._glow }
        }
    }

    // ── 6. 基座状态带（可信底座 / 同口径 / 版本由 statusSlot 注入）──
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
        // 身份 B-3：三原则点（著作「可证伪 / 可降级 / 可审计」；纯几何，不使用状态色）
        // a11y: decorative
        Item {
            anchors { left: parent.left; leftMargin: root._gap; top: parent.top; topMargin: root._unit }
            width: 54; height: 10
            z: NovaTheme.zMarginals
            Repeater {
                model: 3
                Rectangle {
                    required property int index
                    x: index * 22
                    y: 3
                    width: 6; height: 6; radius: 3
                    color: index === 0 ? root._ink : (index === 1 ? root._inkSoft : root._divider)
                    opacity: 0.9
                }
            }
        }
    }

    // ── 7. 人在回路闸门浮层（著作「人保留目标设定 / 规则审定 / 高风险审批 / 否决权」）──
    // 业务注入须为透明 Item；壳只预留呈现位，不判定、不执行、不预设「高危/二次确认」语义
    Item {
        id: _gate
        anchors.fill: parent
        z: NovaTheme.zFixedDrawer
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
