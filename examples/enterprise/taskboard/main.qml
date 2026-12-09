// examples/enterprise/taskboard/main.qml
// 工单台 · pyside-orbit 企业级旗舰栈演示界面。
//
// 界面只用库内组件（NovaBtn / NovaChip / Orbit.NovaSegmented）与 NovaTheme 令牌，
// 零手搓控件、零硬编码配色。数据面全部来自 `board`（NovaEntityFacade）：
// 分页、未提交标记、撤销、提交、草稿都在 Python 侧，本文件不写一行业务逻辑。
//
// board / boardStats 由 run.py 经 setContextProperty 注入，qmllint 静态不可见，
// 故关闭 unqualified 类别（examples 本不进门禁扫描，仍按「不将就」做到 0 warning）。
// qmllint disable unqualified
pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import Nova.Services
import Nova.Controls
import Nova.Orbit as Orbit

ApplicationWindow {
    id: win
    width: 1360
    height: 860
    minimumWidth: 980
    minimumHeight: 640
    visible: true
    color: NovaTheme.page
    title: "工单台 · pyside-orbit 企业级旗舰栈"

    // ── 三象主题（昼 / 星 / 夜）：顺序即分段条左中右 ──
    property string themeMode: "deepspace"
    readonly property var themeTrio: [
        { value: "light", label: "昼", title: "亮色" },
        { value: "deepspace", label: "星", title: "深空科技风" },
        { value: "dark", label: "夜", title: "暗色" }
    ]
    function applyTheme() {
        NovaTheme.setDark(win.themeMode !== "light")
        NovaTheme.setBrand(win.themeMode === "light" ? "#5B6EF5"
                          : win.themeMode === "dark" ? "#7C8CFF" : "#45D6E8")
    }
    Component.onCompleted: win.applyTheme()
    onThemeModeChanged: win.applyTheme()

    // ── 提示条：错误与提交结果共用一条，3 秒自动收起 ──
    property string notice: ""
    property bool noticeBad: false
    function toast(text, bad) {
        win.notice = text
        win.noticeBad = bad === true
        noticeTimer.restart()
    }
    Timer {
        id: noticeTimer
        interval: 3200
        onTriggered: win.notice = ""
    }

    Connections {
        target: board
        function onErrorRaised(message) { win.toast(message, true) }
        function onCommitted(result) { win.toast("已保存 · " + result.summary, false) }
        function onValidationFailed(errors) {
            win.toast("有 " + Object.keys(errors).length + " 项不符合要求，请检查", true)
        }
    }

    // ── 行状态色：1 新增 / 2 修改 / 3 删除 ──
    function statusColor(s) {
        return s === 1 ? NovaTheme.positive
             : s === 2 ? NovaTheme.warning
             : s === 3 ? NovaTheme.negative
             : "transparent"
    }
    function statusLabel(s) {
        return s === 1 ? "新增" : s === 2 ? "修改" : s === 3 ? "删除" : ""
    }
    function priorityLabel(p) {
        return p === 2 ? "特急" : p === 1 ? "紧急" : "普通"
    }
    function priorityColor(p) {
        return p === 2 ? NovaTheme.negative : p === 1 ? NovaTheme.warning : NovaTheme.textMuted
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 0

        // ── 顶栏 ──────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 72
            color: NovaTheme.surface

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: NovaTheme.spacingL
                anchors.rightMargin: NovaTheme.spacingL
                spacing: NovaTheme.spacingM

                ColumnLayout {
                    spacing: 2
                    Text {
                        text: "工单台"
                        color: NovaTheme.textColor
                        font.pixelSize: 20
                        font.weight: Font.DemiBold
                    }
                    Text {
                        text: "SQLite · 分页懒加载 · 未提交改动 · 审计台账"
                        color: NovaTheme.textMuted
                        font.pixelSize: 12
                    }
                }

                Item { Layout.fillWidth: true }

                NovaChip {
                    text: boardStats.total + " 张工单"
                    outlined: true
                    dense: true
                    tint: NovaTheme.textMuted
                }
                NovaChip {
                    text: "已载入 " + boardStats.loaded
                    outlined: true
                    dense: true
                    tint: NovaTheme.primary
                }
                NovaChip {
                    text: "待提交 " + boardStats.pending
                    filled: true
                    dense: true
                    tint: boardStats.pending > 0 ? NovaTheme.warning : NovaTheme.positive
                }

                Orbit.NovaSegmented {
                    objectName: "themeSegmented"
                    modelValue: win.themeMode
                    options: win.themeTrio
                    tint: NovaTheme.primary
                    trackColor: NovaTheme.surfaceAlt
                    thumbColor: NovaTheme.primary
                    textColor: NovaTheme.textMuted
                    activeTextColor: NovaTheme.textOnPrimary
                    onValueChanged: function (v) { if (v) win.themeMode = v }
                }
            }
        }

        // ── 表头 ──────────────────────────────────────────────
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 36
            color: NovaTheme.surfaceAlt

            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: NovaTheme.spacingL + 12
                anchors.rightMargin: NovaTheme.spacingL
                spacing: NovaTheme.spacingM

                Text { text: "工单号"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.preferredWidth: 130 }
                Text { text: "内容"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.fillWidth: true }
                Text { text: "负责人"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.preferredWidth: 90 }
                Text { text: "优先级"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.preferredWidth: 80 }
                Text { text: "状态"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.preferredWidth: 80 }
                Text { text: "操作"; color: NovaTheme.textMuted; font.pixelSize: 12
                       Layout.preferredWidth: 72 }
            }
        }

        // ── 数据行 ────────────────────────────────────────────
        // QtQuick 的 ListView 没有 background 属性，所以在外面垫一层不透明底：
        // delegate 若用 transparent，离屏抓图的 alpha=0 会存成黑块（深色主题看不出来，
        // 亮色下整行变黑）。这层底同时保证行色与主题一致。
        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true

            Rectangle {
                anchors.fill: parent
                color: NovaTheme.page
            }

        ListView {
            id: list
            anchors.fill: parent
            clip: true
            model: board.records
            cacheBuffer: 2400
            ScrollBar.vertical: ScrollBar {}
            boundsBehavior: Flickable.StopAtBounds

            delegate: Rectangle {
                id: row
                required property int index
                required property int editStatus
                required property string rowKey
                required property string ticket
                required property string title
                required property string owner
                required property int priority
                required property int status

                readonly property bool markedDeleted: row.editStatus === 3
                width: list.width
                height: 54
                color: row.index % 2 === 0 ? NovaTheme.page : NovaTheme.surfaceAlt

                // 左侧编辑态色条：新增绿 / 修改橙 / 删除红
                Rectangle {
                    width: 4
                    height: parent.height
                    color: win.statusColor(row.editStatus)
                    visible: row.editStatus !== 0
                }

                RowLayout {
                    anchors.fill: parent
                    anchors.leftMargin: NovaTheme.spacingL + 12
                    anchors.rightMargin: NovaTheme.spacingL
                    spacing: NovaTheme.spacingM

                    Text {
                        text: row.ticket
                        color: NovaTheme.textMuted
                        font.pixelSize: 12
                        font.family: "Consolas"
                        Layout.preferredWidth: 130
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        text: row.title
                        color: row.markedDeleted ? NovaTheme.textMuted : NovaTheme.textColor
                        font.pixelSize: 14
                        font.strikeout: row.markedDeleted
                        elide: Text.ElideRight
                        Layout.fillWidth: true
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        text: row.owner
                        color: NovaTheme.textColor
                        font.pixelSize: 13
                        Layout.preferredWidth: 90
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        text: win.priorityLabel(row.priority)
                        color: win.priorityColor(row.priority)
                        font.pixelSize: 12
                        Layout.preferredWidth: 80
                        Layout.alignment: Qt.AlignVCenter
                    }
                    Text {
                        text: win.statusLabel(row.editStatus) !== "" ? win.statusLabel(row.editStatus)
                            : (row.status === 2 ? "已完成" : row.status === 1 ? "处理中" : "待处理")
                        color: win.statusLabel(row.editStatus) !== ""
                            ? win.statusColor(row.editStatus) : NovaTheme.textMuted
                        font.pixelSize: 12
                        Layout.preferredWidth: 80
                        Layout.alignment: Qt.AlignVCenter
                    }
                    RowLayout {
                        Layout.preferredWidth: 72
                        spacing: 2
                        NovaBtn {
                            text: row.editStatus === 3 ? "恢复" : "删除"
                            variant: "flat"
                            size: "sm"
                            dense: true
                            tint: row.editStatus === 3 ? NovaTheme.positive : NovaTheme.negative
                            onClicked: row.editStatus === 3 ? board.restoreRow(row.index)
                                                            : board.removeRow(row.index)
                        }
                    }
                }

                MouseArea {
                    anchors.fill: parent
                    z: -1
                    onClicked: list.currentIndex = row.index
                }
            }

            // 首次进入时 ListView 会自己问 canFetchMore；这里在末尾再补一枪，
            // 覆盖"窗口比一页还高"的极端情况。
            onAtYEndChanged: if (atYEnd) board.loadMore()
        }
        }

        // ── 底栏 ──────────────────────────────────────────────
        // 用锚定而不是 RowLayout：按钮从右往左钉死，空间再紧也不会把最后一个按钮
        // 顶出右边界（RowLayout 在内容超宽时只会压缩，不会保证可见）。
        Rectangle {
            id: footer
            Layout.fillWidth: true
            Layout.preferredHeight: 64
            color: NovaTheme.surface

            Text {
                id: footerStatus
                anchors.left: parent.left
                anchors.leftMargin: NovaTheme.spacingL
                anchors.verticalCenter: parent.verticalCenter
                text: boardStats.statusText
                color: boardStats.pending > 0 ? NovaTheme.warning : NovaTheme.textMuted
                font.pixelSize: 13
            }

            NovaBtn {
                id: commitBtn
                anchors.right: parent.right
                anchors.rightMargin: NovaTheme.spacingL
                anchors.verticalCenter: parent.verticalCenter
                text: board.busy ? "提交中…" : ("保存全部 (" + board.dirtyCount + ")")
                size: "sm"
                tint: NovaTheme.primary
                disable: !board.dirty || board.busy
                loading: board.busy
                onClicked: board.commitAll()
            }
            NovaBtn {
                id: cancelBtn
                anchors.right: commitBtn.left
                anchors.rightMargin: NovaTheme.spacingM
                anchors.verticalCenter: parent.verticalCenter
                text: "撤销改动"
                variant: "flat"
                size: "sm"
                tint: NovaTheme.textMuted
                disable: !board.dirty || board.busy
                onClicked: board.cancelAll()
            }
            NovaBtn {
                id: addBtn
                anchors.right: cancelBtn.left
                anchors.rightMargin: NovaTheme.spacingM
                anchors.verticalCenter: parent.verticalCenter
                text: "新增工单"
                variant: "flat"
                size: "sm"
                tint: NovaTheme.primary
                disable: board.busy
                onClicked: board.appendRow({
                    ticket: "WO-N" + Math.floor(Math.random() * 900000 + 100000),
                    title: "新工单（待填写）",
                    owner: "",
                    priority: 0,
                    status: 0
                })
            }

            Text {
                anchors.left: footerStatus.right
                anchors.right: addBtn.left
                anchors.leftMargin: NovaTheme.spacingM
                anchors.rightMargin: NovaTheme.spacingM
                anchors.verticalCenter: parent.verticalCenter
                text: win.notice
                color: win.noticeBad ? NovaTheme.negative : NovaTheme.positive
                font.pixelSize: 13
                elide: Text.ElideRight
                horizontalAlignment: Text.AlignRight
            }
        }
    }
}
