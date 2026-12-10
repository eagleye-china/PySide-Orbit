// src/pyside_orbit/qml/Nova/Orbit/Controls/NovaSegmented.qml
// NovaSegmented ·「三象 / Trinity」分段选择器（Segmented Control · 旗舰级）
//
// 定位：多档互斥选择（典型 3 档：左 / 中 / 右），滑块在轨道内**平滑滑动**到选中段。
//   与库内既有两件的关系（三者互不替代）：
//     · NovaToggle    —— bool 开关（轨道 + 滑块两端位），语义「开 / 关」，
//                        indeterminate 是「半选/未定」，**不是**第三个平等选项；
//     · NovaBtnToggle —— 多档按钮组（N 个并列按钮，选中者着色），形态是「按钮堆叠」，
//                        没有轨道与滑动滑块；
//     · NovaSegmented —— 本件：单一轨道 + 单滑块 + N 段命中区，形态是「分段条」。
//   为什么独立成件而非硬塞 NovaToggle：NovaToggle 继承 NovaCheckbox，`checked` 是 bool、
//   `indeterminate` 是「未定」语义，`Accessible.checked` 只有二值，无法向读屏表达
//   「当前停在中间档」；且其 thumb 只有 x = 3 / trackW-thumbD-3 两个落点。
//
// 命名：类名走 Nova 组件命名链（Nova + 名词，对标业界 segmented control 术语）；
//   旗舰版名 **「三象」· Trinity** —— 昼（light）/ 星（deepspace）/ 夜（dark）三象归一。
//   本件在 prescript 里正是承载「亮色 / 深空科技风 / 暗色」三主题切换的那个开关。
//
// 契约：
//   · 受控值：`modelValue` 单值 + `valueChanged(var)`，写回由宿主承担（同 NovaBtnToggle）；
//   · 零手搓交互控件：命中区一律用 Nova.Controls.NovaBtn（flat / 透明 / 不参与焦点），
//     键盘、禁用、点击全部走库内既有实现；轨道与滑块是纯绘制 Rectangle；
//   · 各段均分（分段条常态），文字超长 elide；
//   · 外观令牌全部取 Nova.Services.NovaTheme，不新增主题令牌；宿主可经
//     tint / trackColor / thumbColor / textColor / activeTextColor 换肤（prescript 用 AppTheme）；
//   · 坑位 70 库侧兜底：注入的 Python QVariantList 在 QML 侧 `Array.isArray()` 恒 false，
//     故归一化同时接受真 JS 数组与 array-like（读 `.length` 逐项取），宿主无需预转换。
import QtQuick
import Nova.Controls
import Nova.Services
import Nova.Behaviors

Item {
    id: root

    // ── 可访问性（WCAG 2.1 AA）：单一 radio 语义，子按钮不重复上报 ──
    property string a11yLabel: ""
    readonly property string _selText: {
        var it = _items[_index]
        return it ? it.label : ""
    }
    Accessible.role: Accessible.RadioButton
    Accessible.name: a11yLabel !== "" ? a11yLabel : _selText
    Accessible.description: _selText !== "" ? qsTr("当前：%1").arg(_selText) : ""
    Accessible.checkable: true
    Accessible.checked: _index >= 0
    Accessible.focusable: !disable
    Accessible.focused: activeFocus
    activeFocusOnTab: !disable
    Keys.onRightPressed: root._step(1)
    Keys.onLeftPressed: root._step(-1)
    Keys.onDownPressed: root._step(1)
    Keys.onUpPressed: root._step(-1)
    Keys.onSpacePressed: root._step(1)
    Keys.onReturnPressed: root._step(1)
    Keys.onEnterPressed: root._step(1)

    // ── 值与选项（受控）────────────────────────────────────────
    property var modelValue: null            // 单个值（与 options[].value 等值判定）
    property var options: []                 // [{label, value, icon, disable}] 或标量
    property bool clearable: false           // 再点已选段 → 清空

    // ── 状态（契约统一）────────────────────────────────────────
    property bool disable: false
    property bool readonly: false

    // hover 输入层→视觉层桥梁：`_` 私有，不进冻结面（_is_public 排除下划线前缀）。
    // 命中区是 opacity:0 的 NovaBtn（点击/键盘有效但视觉反馈被隐藏），故另设透明
    // hit-free MouseArea 只探 hover、不吞点击，驱动滑块的三层霓虹辉光。
    readonly property bool _hovered: hoverMa.containsMouse

    // ── 外观 ──────────────────────────────────────────────────
    property string size: "md"               // sm | md | lg
    property bool dense: false
    property int radius: -1                  // -1 = 胶囊（高度一半）
    property color tint: NovaTheme.primary          // 品牌色：滑块描边 + 选中文字
    property color trackColor: NovaTheme.surfaceAlt // 轨道底
    property color thumbColor: NovaTheme.surface    // 滑块底（抬升面）
    property color textColor: NovaTheme.textColor   // 未选中文字
    property color activeTextColor: tint            // 选中文字

    signal valueChanged(var value)

    // ── 选项归一化（坑位 70 库侧兜底）──────────────────────────
    readonly property var _items: {
        var src = options
        var out = []
        if (src === null || src === undefined) return out
        var n = 0
        if (src instanceof Array || Array.isArray(src)) n = src.length
        else if (typeof src.length === "number") n = src.length   // QVariantList
        else return out
        for (var i = 0; i < n; ++i) {
            var o = src[i]
            if (o === null || o === undefined) continue
            if (typeof o === "object")
                out.push({
                    label: String(o.label !== undefined && o.label !== null ? o.label : o.value),
                    value: o.value,
                    icon: String(o.icon || ""),
                    disable: o.disable === true
                })
            else
                out.push({ label: String(o), value: o, icon: "", disable: false })
        }
        return out
    }

    readonly property int _count: _items.length

    function _isOn(v) {
        if (modelValue === null || modelValue === undefined) return false
        return String(modelValue) === String(v)
    }

    readonly property int _index: {
        for (var i = 0; i < _items.length; ++i)
            if (_isOn(_items[i].value)) return i
        return -1
    }

    // ── 值管道（受控：写回由宿主承担）──────────────────────────
    function _pick(i) {
        if (disable || readonly) return false
        if (i < 0 || i >= _items.length) return false
        if (_items[i].disable) return false
        if (root._index === i) {
            if (!clearable) {
                root.forceActiveFocus()
                return false
            }
            root.modelValue = null
            root.valueChanged(null)
            return true
        }
        root.modelValue = _items[i].value
        root.valueChanged(_items[i].value)
        root.forceActiveFocus()
        return true
    }

    function _step(dir) {
        if (disable || readonly || _count === 0) return
        var cur = root._index
        var next = cur < 0 ? (dir > 0 ? 0 : _count - 1)
                           : (cur + dir + _count) % _count
        // 跳过禁用段（最多绕一圈）
        for (var k = 0; k < _count && _items[next].disable; ++k)
            next = (next + dir + _count) % _count
        if (!_items[next].disable) _pick(next)
    }

    // 编程通道
    function select(value) {
        for (var i = 0; i < _items.length; ++i)
            if (_isOn(_items[i].value)) return _pick(i)
        for (var j = 0; j < _items.length; ++j)
            if (String(_items[j].value) === String(value)) return _pick(j)
        return false
    }
    function clear() {
        root.modelValue = null
        root.valueChanged(null)
    }

    // ── 尺寸 ──────────────────────────────────────────────────
    readonly property real _h: dense ? 26 : (size === "sm" ? 28 : (size === "lg" ? 40 : 34))
    readonly property real _padX: size === "sm" ? 10 : (size === "lg" ? 18 : 14)
    readonly property real _fs: size === "sm" ? 12 : (size === "lg" ? 15 : 13)
    readonly property real _r: radius >= 0 ? radius : _h / 2
    readonly property real _inset: 3                     // 滑块与轨道内边距
    readonly property real _thumbD: _h - _inset * 2
    readonly property real _segW: Math.max(1, width - _inset * 2) / Math.max(1, _count)

    implicitHeight: _h
    implicitWidth: Math.max(96, _count * 64)

    // ── 轨道 ──────────────────────────────────────────────────
    Rectangle {
        id: track
        anchors.fill: parent
        radius: root._r
        color: root.trackColor
        border.width: 1
        border.color: NovaTheme.outline
        opacity: root.disable ? 0.5 : 1
        Behavior on color { ColorAnimation { duration: 160 } }
    }

    // ── 滑块（唯一绘制件；位置由 _index 驱动，平滑滑动）──────────
    Rectangle {
        id: thumb
        visible: root._count > 0 && root._index >= 0
        y: root._inset
        height: root._thumbD
        width: root._segW
        x: root._inset + root._index * root._segW
        radius: Math.max(0, root._r - root._inset)
        color: root.thumbColor
        border.width: 1
        border.color: root.tint
        opacity: root.disable ? 0.6 : 1
        z: 1  // 三层：辉光(0) < 滑块(1) < 文字(2)；滑块压住柔光、文字压住滑块
        Behavior on x { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Behavior on width { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: 160 } }
    }

    // hover 霓虹辉光（Neon · 选型定稿）：与 NovaToggle/Checkbox/Radio 同款三层同心柔光，
    // 由内到外 alpha .24/.13/.07、直径按 thumb 高度 ×3.0、三层 100%/74%/50%，
    // 400ms OutQuart + scale 0.7→1 展开；静态全隐。消费私有 _hovered。
    // 分段条是横向胶囊，辉光取 thumb 高度作基准（避免按宽度撑出整条光带）。
    Item {
        anchors.centerIn: thumb
        visible: thumb.visible
        width: root._thumbD * 3.0; height: width
        z: 0  // 辉光在滑块(z:1)与文字层(z:2)之下，只从滑块四周透出
        Rectangle {
            anchors.fill: parent
            radius: width / 2
            color: Qt.rgba(root.tint.r, root.tint.g, root.tint.b,
                           root._hovered && !root.disable && !root.readonly ? 0.07 : 0)
            Behavior on color { ColorAnimation { duration: 400; easing.type: Easing.OutQuart } }
        }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.74; height: width
            radius: width / 2
            color: Qt.rgba(root.tint.r, root.tint.g, root.tint.b,
                           root._hovered && !root.disable && !root.readonly ? 0.13 : 0)
            Behavior on color { ColorAnimation { duration: 400; easing.type: Easing.OutQuart } }
        }
        Rectangle {
            anchors.centerIn: parent
            width: parent.width * 0.5; height: width
            radius: width / 2
            color: Qt.rgba(root.tint.r, root.tint.g, root.tint.b,
                           root._hovered && !root.disable && !root.readonly ? 0.24 : 0)
            Behavior on color { ColorAnimation { duration: 400; easing.type: Easing.OutQuart } }
        }
        scale: (root._hovered && !root.disable && !root.readonly) ? 1 : 0.7
        Behavior on scale { NumberAnimation { duration: 400; easing.type: Easing.OutQuart } }
    }

    // ── 分段命中区（复用库内 NovaBtn，零手搓交互；不参与焦点、不重复上报）──
    Row {
        id: segRow
        anchors.fill: parent
        anchors.margins: root._inset
        spacing: 0
        z: 2  // 文字/图标压在滑块(z:1)之上：修复选中段文字被白色 thumb 盖住
        Repeater {
            model: root._items
            delegate: Item {
                id: cell
                required property int index
                required property var modelData
                readonly property bool on: root._index === cell.index
                width: segRow.width / Math.max(1, root._count)
                height: segRow.height

                NovaBtn {
                    anchors.fill: parent
                    variant: "flat"
                    size: root.size
                    dense: root.dense
                    text: ""                    // 文字由下方 Text 层渲染（配色随选中态）
                    icon: ""
                    tint: root.tint
                    disable: root.disable || root.readonly || cell.modelData.disable
                    a11yLabel: cell.modelData.label
                    activeFocusOnTab: false     // 焦点归 root（单一 radio 语义）
                    Accessible.ignored: true
                    Accessible.focusable: false
                    opacity: 0                  // 仅作命中区与按压反馈，不参与绘制
                    onClicked: root._pick(cell.index)
                }
                // 图标（可选，前置）
                NovaIcon {
                    id: cellIcon
                    visible: cell.modelData.icon !== ""
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left
                    anchors.leftMargin: root._padX
                    icon: cell.modelData.icon
                    size: root._fs + 2
                    color: cell.on ? root.activeTextColor
                                   : (root.disable ? NovaTheme.textMuted : root.textColor)
                    Behavior on color { ColorAnimation { duration: 160 } }
                }
                // 文字层：选中 = 品牌色 + DemiBold / 未选 = 正文字
                Text {
                    id: cellLabel
                    anchors.centerIn: parent
                    anchors.horizontalCenterOffset: cellIcon.visible ? (root._fs + 2) / 2 + 3 : 0
                    width: Math.max(0, parent.width - root._padX * 2
                                    - (cellIcon.visible ? root._fs + 8 : 0))
                    text: cell.modelData.label
                    color: cell.on ? root.activeTextColor
                                   : (root.disable ? NovaTheme.textMuted : root.textColor)
                    font.pixelSize: root._fs
                    font.weight: cell.on ? Font.DemiBold : Font.Normal
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                    elide: Text.ElideRight
                    Behavior on color { ColorAnimation { duration: 160 } }
                }
            }
        }
    }

    // hover 探测层：置于最上层只探 containsMouse；acceptedButtons 置 NoButton 使点击
    // 穿透到下方 NovaBtn 命中区（复用其键盘/禁用/点击契约，零手搓交互）。
    MouseArea {
        id: hoverMa
        anchors.fill: parent
        hoverEnabled: !root.disable && !root.readonly
        acceptedButtons: Qt.NoButton
        z: 10
    }

    // 焦点环（键盘模态可见；offset 2 = 外扩，不与轨道描边重叠）
    NovaFocusRing { target: root; offset: 2 }
}
