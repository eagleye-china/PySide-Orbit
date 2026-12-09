// examples/gallery/layout_shells.qml
// 提升组合壳独立画廊：13 项逐项真实预览 + 实时调参面板 + 明暗切换
// T57（2026-12-09）：13 个提升组合壳实现迁入 pyside-orbit，本画廊随实现落位（NovaKiosk / NovaSmart 首次获得独立页）；
// nova 侧 examples/gallery/layout_shells.qml 只留 10 个布局原语。
// 满足组合宪法 0.2.0 第 8 章 Gallery 门禁：每个 Shell 独立预览、可独立加载、脱离业务、调参面板
// 运行：python examples/gallery/layout_shells.py
import QtQuick
import QtQuick.Controls
import Nova.Services
import Nova.Controls
import Nova.Orbit

ApplicationWindow {
    id: win
    width: 1180
    height: 780
    visible: true
    title: "pyside-orbit · 提升组合壳（13 项 · 自研组合根）"
    color: NovaTheme.page

    Component.onCompleted: NovaScreen.source = win

    readonly property var shellNames: [
        "NovaSetupWizard", "NovaDesktop", "NovaMobile", "NovaFlexLayout",
        "NovaChat", "NovaAgent", "NovaDE", "NovaCopilot",
        "NovaAIReport", "NovaOrbit", "NovaIncubator", "NovaKiosk", "NovaSmart"
    ]
    readonly property var shellPages: [
        pgSetupWizard, pgDesktop, pgMobile, pgFlex, pgChat, pgAgent, pgDE, pgCopilot,
        pgAIReport, pgOrbit, pgIncubator, pgKiosk, pgSmart
    ]

    property bool collapsed: false
    property bool showBars: true
    property int panelSize: 240

    // ── 顶栏 ──
    Rectangle {
        id: top
        anchors { top: parent.top; left: parent.left; right: parent.right }
        height: 52
        color: NovaTheme.surface
        Row {
            anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: NovaTheme.spacingL }
            spacing: NovaTheme.spacingM
            Text { text: "Prescient Layout Shell"; color: NovaTheme.textColor; font.pixelSize: NovaTheme.fontL; font.bold: true }
            NovaChip { text: win.shellNames.length + " 项"; outlined: true; dense: true }
        }
        NovaBtn {
            anchors { right: parent.right; verticalCenter: parent.verticalCenter; rightMargin: NovaTheme.spacingL }
            icon: NovaTheme.isDark ? "☀" : "🌙"; variant: "flat"
            onClicked: NovaTheme.toggleDark()
        }
        NovaSeparator { anchors { bottom: parent.bottom; left: parent.left; right: parent.right } }
    }

    // ── 左侧 13 项导航 ──
    Rectangle {
        id: nav
        anchors { top: top.bottom; bottom: parent.bottom; left: parent.left }
        width: 210
        color: NovaTheme.surfaceAlt
        property int currentIndex: 0
        ListView {
            objectName: "shellNav"
            anchors.fill: parent
            model: win.shellNames
            currentIndex: 0
            onCurrentIndexChanged: nav.currentIndex = currentIndex
            delegate: Item {
                width: nav.width; height: 36
                Rectangle {
                    anchors.fill: parent
                    readonly property bool isCurrent: ListView.view && ListView.view.currentIndex === index
                    color: isCurrent ? NovaTheme.primary : NovaTheme.surfaceAlt
                    opacity: isCurrent ? 0.18 : 1
                }
                Text {
                    anchors { left: parent.left; verticalCenter: parent.verticalCenter; leftMargin: NovaTheme.spacingM }
                    text: modelData; color: NovaTheme.textColor; font.pixelSize: NovaTheme.fontS
                }
                MouseArea { anchors.fill: parent; onClicked: ListView.view.currentIndex = index }
            }
        }
    }

    // ── 右侧预览 + 调参 ──
    Item {
        anchors { top: top.bottom; bottom: parent.bottom; left: nav.right; right: parent.right }
        Rectangle { anchors.fill: parent; color: NovaTheme.page }

        Loader {
            id: preview
            objectName: "shellPreview"
            anchors { top: parent.top; left: parent.left; right: paramPanel.left; bottom: parent.bottom }
            sourceComponent: win.shellPages[nav.currentIndex]
        }

        Rectangle {
            id: paramPanel
            anchors { top: parent.top; right: parent.right; bottom: parent.bottom }
            width: 232
            color: NovaTheme.surface
            NovaSeparator { anchors { left: parent.left; top: parent.top; bottom: parent.bottom } }
            Column {
                anchors { top: parent.top; left: parent.left; right: parent.right; margins: NovaTheme.spacingM }
                spacing: NovaTheme.spacingM
                Text { text: "调参面板"; color: NovaTheme.textColor; font.pixelSize: NovaTheme.fontM; font.bold: true }
                Text { text: win.shellNames[nav.currentIndex]; color: NovaTheme.primary; font.pixelSize: NovaTheme.fontS; wrapMode: Text.Wrap }
                Row {
                    spacing: NovaTheme.spacingS
                    Text { text: "折叠/收起"; color: NovaTheme.textColor; anchors.verticalCenter: parent.verticalCenter }
                    CheckBox { checked: win.collapsed; onCheckedChanged: win.collapsed = checked }
                }
                Row {
                    spacing: NovaTheme.spacingS
                    Text { text: "显示栏"; color: NovaTheme.textColor; anchors.verticalCenter: parent.verticalCenter }
                    CheckBox { checked: win.showBars; onCheckedChanged: win.showBars = checked }
                }
                Column {
                    spacing: 4
                    Text { text: "侧栏/面板尺寸 " + win.panelSize; color: NovaTheme.textColor; font.pixelSize: NovaTheme.fontS }
                    Slider {
                        width: 200; from: 120; to: 420; stepSize: 20; value: win.panelSize
                        onValueChanged: win.panelSize = value
                    }
                }
                Text {
                    text: "所有槽位注入可视化占位块；\n左侧切换 13 个提升组合壳。\n无业务语义 · 令牌驱动 · 可独立加载。"
                    color: NovaTheme.textMuted; font.pixelSize: NovaTheme.fontXS; wrapMode: Text.Wrap
                }
            }
        }
    }

    // ── 13 个独立预览页（11 项随 T56 迁入 + Kiosk/Smart 于 T57 补页）──

    Component { id: pgSetupWizard; NovaSetupWizard { anchors.fill: parent; stepCount: 4; currentStep: 1; showSteps: win.showBars
        stepsSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "① ─ ② ─ ③ ─ ④"; color: NovaTheme.primary } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "NovaSetupWizard · 步骤内容"; color: NovaTheme.textColor } }
        controlsSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "上一步 | 下一步"; color: NovaTheme.textColor } } } }
    Component { id: pgDesktop; NovaDesktop { anchors.fill: parent; showMenu: win.showBars; showToolbar: win.showBars; showStatus: win.showBars
        pageSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "NovaDesktop · 桌面根壳"; color: NovaTheme.textColor } } } }
    Component { id: pgMobile; NovaMobile { anchors.fill: parent; width: Math.min(390, parent.width); anchors.horizontalCenter: parent.horizontalCenter
        showHeader: win.showBars; showBottomNav: win.showBars; safeTop: 24; safeBottom: 16
        headerSlot: Rectangle { color: NovaTheme.primary; Text { anchors.centerIn: parent; text: "Mobile Header"; color: NovaTheme.textOnPrimary } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "NovaMobile"; color: NovaTheme.textColor } }
        bottomNavSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "◉ 导航"; color: NovaTheme.textColor } } } }
    Component { id: pgFlex; NovaFlexLayout { anchors.fill: parent; columns: 3; showHeader: win.showBars
        headerSlot: Rectangle { color: NovaTheme.primary; Text { anchors.centerIn: parent; text: "大屏 Header"; color: NovaTheme.textOnPrimary } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "NovaFlexLayout · 3 栏"; color: NovaTheme.textColor } } } }
    Component { id: pgChat; NovaChat { anchors.fill: parent; navSize: 56; conversationSize: win.panelSize; detailSize: win.panelSize
        conversationCollapsed: win.collapsed; detailCollapsed: win.collapsed
        showNav: win.showBars; showHeader: win.showBars; showComposer: win.showBars
        navSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "▤"; color: NovaTheme.primary; font.pixelSize: NovaTheme.fontL } }
        conversationSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "会话列表"; color: NovaTheme.textMuted } }
        headerSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "NovaChat · WorkBuddy 主窗口"; color: NovaTheme.textColor } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "对话区（注入 NovaChatMessage 气泡）"; color: NovaTheme.textColor } }
        composerSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "输入区 / 工具栏"; color: NovaTheme.textMuted } }
        detailSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "详情 / 上下文"; color: NovaTheme.textMuted } } } }

    // ── 1.1.0 四个 AI 智能组合根（调参页占位块，与独立 showcase 分工）──
    Component { id: pgAgent; NovaAgent { anchors.fill: parent; taskSize: win.panelSize; verifySize: win.panelSize
        taskCollapsed: win.collapsed; verifyCollapsed: win.collapsed
        showTask: win.showBars; showPlan: win.showBars; showApproval: win.showBars
        taskSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "任务列 / DAG"; color: NovaTheme.textMuted } }
        planSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "NovaAgent · 编排规划"; color: NovaTheme.textColor } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "执行画布（注入 DAG 节点）"; color: NovaTheme.textColor } }
        approvalSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "审批闸门 · HIGH 风险复核"; color: NovaTheme.textMuted } }
        verifySlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "外部信号验证轨"; color: NovaTheme.textMuted } } } }
    Component { id: pgDE; NovaDE { anchors.fill: parent; queueSize: win.panelSize; slaSize: win.panelSize
        queueCollapsed: win.collapsed; slaCollapsed: win.collapsed
        showQueue: win.showBars; showRole: win.showBars; showHandoff: win.showBars
        roleSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "NovaDE · 岗位条（应付单据处理）"; color: NovaTheme.primary } }
        queueSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "任务队列"; color: NovaTheme.textMuted } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "工作画布（跨系统处理）"; color: NovaTheme.textColor } }
        slaSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "SLA / 队伍治理轨"; color: NovaTheme.textMuted } }
        handoffSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "人工交接条 · Auto/Draft/Handoff"; color: NovaTheme.textMuted } } } }
    Component { id: pgCopilot; NovaCopilot { anchors.fill: parent; suggestSize: win.panelSize; gateSize: win.panelSize
        suggestCollapsed: win.collapsed; gateCollapsed: win.collapsed
        showSuggest: win.showBars; showInline: win.showBars; showGate: win.showBars
        inlineSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "NovaCopilot · 内联建议条"; color: NovaTheme.primary } }
        suggestSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "建议列"; color: NovaTheme.textMuted } }
        contentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "工作画布（grounding 上下文）"; color: NovaTheme.textColor } }
        gateSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "动作闸门 · 确认/撤销"; color: NovaTheme.textMuted } } } }

    // ── 1.1.0 第 19 个组合根 · NovaOrbit 意图轨道工作台（七槽占位预览）──
    Component { id: pgOrbit; NovaOrbit { anchors.fill: parent; railSize: win.panelSize; canvasSize: win.panelSize
        railCollapsed: win.collapsed; canvasCollapsed: win.collapsed
        showGlobal: win.showBars; showRail: win.showBars; showCanvas: win.showBars; showComposer: win.showBars; showMap: win.showBars
        globalSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "NovaChat 全局栏 · 身份/租户/搜索"; color: NovaTheme.textColor } }
        railSlot: Rectangle { color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "Orbit Rail · 轨道态势/感知信号"; color: NovaTheme.textMuted } }
        intentSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "Intent Field · 多轨道并行意图场"; color: NovaTheme.textColor } }
        composerSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "统一意图输入栏 · 轨道调度器"; color: NovaTheme.textMuted } }
        canvasSlot: Rectangle { color: NovaTheme.page; Text { anchors.centerIn: parent; text: "Live Canvas · 活产物画布"; color: NovaTheme.textColor } }
        mapSlot: Rectangle { color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "全局轨道地图 · 拓扑视图"; color: NovaTheme.textMuted } }
        overlaySlot: Item {} } }

    // ── 1.2.0 第 20 个组合根 · NovaIncubator 应用孵化器工作台（七槽占位预览 · 本库最后一个组合组件）──
    Component { id: pgIncubator; NovaIncubator { anchors.fill: parent; recipeSize: win.panelSize; validateSize: win.panelSize
        recipeCollapsed: win.collapsed; validateCollapsed: win.collapsed
        showGlobal: win.showBars; showRecipe: win.showBars; showValidate: win.showBars; showPipeline: win.showBars; showCertificate: win.showBars
        globalSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "全局栏 · 身份/配方代号/封版状态"; color: NovaTheme.textColor } }
        recipeSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "配方库 · R1–R5 五套首发配方"; color: NovaTheme.textMuted } }
        stageSlot: Rectangle { anchors.fill: parent; color: NovaTheme.page; Text { anchors.centerIn: parent; text: "孵化舞台 · 七区配方契约"; color: NovaTheme.textColor } }
        pipelineSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "CARF 四阶段条 · 构想/实现/打磨/封版"; color: NovaTheme.textMuted } }
        validateSlot: Rectangle { anchors.fill: parent; color: NovaTheme.page; Text { anchors.centerIn: parent; text: "三重校验 · 配方/契约/门禁"; color: NovaTheme.textColor } }
        certificateSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "封版证书 · 五件套预览"; color: NovaTheme.textMuted } }
        overlaySlot: Item {} } }

    // ── 1.7.0 第 21 个组合根 · NovaAIReport 智能报表工作台（七槽占位预览）──
    Component { id: pgAIReport; NovaAIReport { anchors.fill: parent; diagnosisSize: win.panelSize; querySize: win.panelSize
        diagnosisCollapsed: win.collapsed; queryCollapsed: win.collapsed
        showBenchmark: win.showBars; showDiagnosis: win.showBars; showForecast: win.showBars
        showQuery: win.showBars; showApproval: win.showBars
        benchmarkSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "对标带 · 本厂值 / 行业基线 / 先进基线 / 差距"; color: NovaTheme.textColor } }
        diagnosisSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "诊断轨 · 归因七元组 / 根因排序"; color: NovaTheme.textMuted } }
        reportSlot: Rectangle { anchors.fill: parent; color: NovaTheme.page; Text { anchors.centerIn: parent; text: "主报表区 · 注入 NovaDataGrid"; color: NovaTheme.textColor } }
        forecastSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "预测区间带 · 2–8h 区间 + 模型新鲜度"; color: NovaTheme.textMuted } }
        querySlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "问数轨 · NL2SQL / 每日早报"; color: NovaTheme.textMuted } }
        approvalSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "审批闸门 · 建议→确认→回写"; color: NovaTheme.textMuted } }
        overlaySlot: Item {} } }

    // ── T57 新增 · NovaKiosk 现场值守壳（七槽占位预览；此前无独立页）──
    Component { id: pgKiosk; NovaKiosk { anchors.fill: parent; alarmSize: win.panelSize
        alarmCollapsed: win.collapsed
        showBrand: win.showBars; showRoleBar: win.showBars; showAlarm: win.showBars; showStatus: win.showBars
        brandSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "品牌栏 · 产线/工位标识"; color: NovaTheme.textColor } }
        roleBarSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "角色条 · operator / supervisor / maintainer"; color: NovaTheme.textMuted } }
        pageSlot: Rectangle { anchors.fill: parent; color: NovaTheme.page; Text { anchors.centerIn: parent; text: "值守主页面 · 注入现场看板"; color: NovaTheme.textColor } }
        alarmSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "告警轨 · 分级与确认"; color: NovaTheme.textMuted } }
        statusSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "基座状态带 · 连接/时钟/班次"; color: NovaTheme.textMuted } }
        gateSlot: Rectangle { anchors { right: parent.right; bottom: parent.bottom; rightMargin: 24; bottomMargin: 80 } width: 260; height: 56; radius: NovaTheme.radiusM; color: NovaTheme.surface; border { width: 1; color: NovaTheme.outline }
            Text { anchors.centerIn: parent; text: "处置闸门 · 人工确认"; color: NovaTheme.textColor } }
        overlaySlot: Item {} } }

    // ── T57 新增 · NovaSmart 智慧工厂壳（七槽占位预览；此前无独立页）──
    Component { id: pgSmart; NovaSmart { anchors.fill: parent; navWidth: win.panelSize; detailWidth: win.panelSize
        horizonCollapsed: win.collapsed
        showBrand: win.showBars; showHorizon: win.showBars; showNav: win.showBars; showDetail: win.showBars; showStatus: win.showBars
        brandSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "身份区 · 厂区/车间"; color: NovaTheme.textColor } }
        horizonSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "全局视界带 · 产线全景"; color: NovaTheme.textMuted } }
        navSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "能力域导航（domains 为空时不预设业务）"; color: NovaTheme.textMuted } }
        stageSlot: Rectangle { anchors.fill: parent; color: NovaTheme.page; Text { anchors.centerIn: parent; text: "主舞台 · 闭环呈现位"; color: NovaTheme.textColor } }
        detailSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surfaceAlt; Text { anchors.centerIn: parent; text: "证据 / 溯源带"; color: NovaTheme.textMuted } }
        statusSlot: Rectangle { anchors.fill: parent; color: NovaTheme.surface; Text { anchors.centerIn: parent; text: "基座状态带"; color: NovaTheme.textMuted } }
        gateSlot: Rectangle { anchors { right: parent.right; bottom: parent.bottom; rightMargin: 24; bottomMargin: 24 } width: 280; height: 56; radius: NovaTheme.radiusM; color: NovaTheme.surface; border { width: 1; color: NovaTheme.outline }
            Text { anchors.centerIn: parent; text: "人在回路闸门 · 人工审批/否决"; color: NovaTheme.textColor } } } }
}
