import QtQuick
import "."

Item {
    id: pk
    property string title; property string key; property var names; property var values: names
    property string tip: ""
    property string note: ""
    property bool cycle: false
    property real rowH: 46
    readonly property int at: Math.max(0, values.indexOf(win.t[key]))
    readonly property bool onOff: names.length === 2 && names[0] === "On" && names[1] === "Off"
    FontMetrics { id: labelMeasure; font.family: win.t.font; font.pointSize: 9.2 * win.k; font.bold: true }
    readonly property real maxLabelW: {
        var m = 0
        for (var i = 0; i < names.length; i++) m = Math.max(m, labelMeasure.advanceWidth(String(names[i])))
        return m
    }
    readonly property real segW: names.length * Math.max(52, Math.ceil(maxLabelW) + 20) + 6
    readonly property real baseHeadW: titleMeasure.advanceWidth + 28
    TextMetrics { id: titleMeasure; font.family: win.t.font; font.pointSize: 10 * win.k; text: pk.title }
    readonly property bool stacked: !onOff && !cycle && Math.max(head.implicitWidth, baseHeadW) + segW + 12 > width
    readonly property real headH: Math.max(24, Math.ceil(head.implicitHeight))
    readonly property real stackGap: 8
    readonly property real noteH: note ? noteTxt.implicitHeight + 6 : 0
    readonly property bool flashed: prefsBox.flashKey === pk.key
    function scrollHere() {
        if (!flashed) return
        Qt.callLater(() => {
            var p = pk.mapToItem(body, 0, 0)
            sheet.contentY = Math.max(0, Math.min(Math.max(0, sheet.contentHeight - sheet.height), p.y - 60))
        })
    }
    Component.onCompleted: scrollHere()
    onFlashedChanged: scrollHere()
    width: parent.width; height: implicitHeight
    implicitHeight: (stacked ? headH + stackGap + 36 + 8 : Math.max(rowH, 46)) + noteH
    Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
        color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
        opacity: pk.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
    Row { id: head; spacing: 6; height: pk.headH; y: pk.stacked ? 2 : Math.round((pk.height - pk.noteH - height) / 2)
        Txt { text: pk.title; pt: 10; color: win.t.text; anchors.verticalCenter: parent.verticalCenter }
        Info { tip: pk.tip + (core.costs[pk.key] ? " " + core.costs[pk.key] : ""); anchors.verticalCenter: parent.verticalCenter }
        Undo { key: pk.key; anchors.verticalCenter: parent.verticalCenter } }
    Flip { visible: pk.onOff; anchors.right: parent.right; y: Math.round((pk.height - pk.noteH - height) / 2)
        on: pk.onOff && win.t[pk.key] === pk.values[0]; onFlipped: core.setPref(pk.key, pk.values[on ? 1 : 0]) }
    Chip { visible: pk.cycle; anchors.right: parent.right; y: Math.round((pk.height - pk.noteH - height) / 2)
        label: pk.names[pk.at]; iconD: "M20 12a8 8 0 1 1-2.3-5.6L20 9M20 4v5h-5"; iconAfter: true; iconSz: 12
        onClicked: core.setPref(pk.key, pk.values[(pk.at + 1) % pk.values.length]) }
    Seg { visible: !pk.onOff && !pk.cycle; width: Math.min(pk.segW, pk.width); x: pk.stacked ? 0 : pk.width - width; y: pk.stacked ? pk.headH + pk.stackGap : Math.round((pk.height - pk.noteH - height) / 2)
        names: pk.names; at: pk.values.indexOf(win.t[pk.key]); onPicked: i => core.setPref(pk.key, pk.values[i]) }
    Txt { id: noteTxt; visible: pk.note !== ""; width: pk.width; y: pk.height - pk.noteH + 2; wrapMode: Text.Wrap; pt: 8.2; color: win.t.muted; text: pk.note }
}
