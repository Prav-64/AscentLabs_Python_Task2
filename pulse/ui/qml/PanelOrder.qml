import QtQuick
import "."

Item {
    id: po
    readonly property var labels: ({ side: "Sidebar", player: "Player", list: "Song list" })
    readonly property var keys: win.shelf > 0 ? ["side", "player", "list"] : ["player", "list"]
    readonly property real cell: (width + 8) / keys.length
    property string held: ""
    property int over: -1
    property bool settling: false
    Timer { id: settled; interval: 300; onTriggered: po.settling = false }
    readonly property var preview: {
        var o = win.order.slice()
        var from = o.indexOf(held)
        var to = o.indexOf(win.order.filter(k => keys.indexOf(k) >= 0)[over])
        if (from >= 0 && to >= 0) {
            o[from] = o[to]
            o[to] = held
        }
        return o
    }
    function drop() {
        var next = preview.join(","), changed = next !== win.order.join(",")
        if (changed) {
            settling = true
            settled.restart()
            win.arrange(next)
        }
        held = ""
        over = -1
    }
    readonly property bool flashed: prefsBox.flashKey === "panel_order"
    function scrollHere() {
        if (!flashed) return
        Qt.callLater(() => {
            var p = po.mapToItem(body, 0, 0)
            sheet.contentY = Math.max(0, Math.min(Math.max(0, sheet.contentHeight - sheet.height), p.y - 60))
        })
    }
    Component.onCompleted: scrollHere()
    onFlashedChanged: scrollHere()
    width: parent.width; height: 104
    Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
        color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
        opacity: po.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
    Row { spacing: 6; height: 22; y: 10
        Txt { text: "Panel order"; pt: 10; color: win.t.text; anchors.verticalCenter: parent.verticalCenter }
        Info { tip: "Drag a block onto another to swap them. The sidebar shows on wide windows."; anchors.verticalCenter: parent.verticalCenter }
        Undo { key: "panel_order" } }

    // where the block will land
    Rectangle {
        x: Math.max(0, po.over) * po.cell; y: 42; width: po.cell - 8; height: 48; radius: 12 * win.round
        color: Qt.alpha(win.t.accent, 0.12); border.width: 2; border.color: win.t.accent
        opacity: po.held !== "" ? 1 : 0
        Behavior on x { enabled: po.held !== ""; NumberAnimation { duration: 160 * win.an; easing.type: Easing.OutCubic } }
        Behavior on opacity { NumberAnimation { duration: 120 * win.an } }
    }

    // a fixed model: the blocks are never rebuilt, so they can glide to their new places
    Repeater {
        model: ["side", "player", "list"]
        Rectangle {
            id: block
            readonly property bool lifted: po.held === modelData
            readonly property real home: po.preview.filter(k => po.keys.indexOf(k) >= 0).indexOf(modelData) * po.cell
            visible: po.keys.indexOf(modelData) >= 0
            y: 42; z: lifted ? 2 : glide.running ? 1 : 0
            width: po.cell - 8; height: 48; radius: 12 * win.round
            color: lifted ? win.t.tonal : grab.containsMouse ? Qt.lighter(win.t.field, 1.18) : win.t.field
            scale: lifted ? 1.05 : 1
            Behavior on color { ColorAnimation { duration: 120 * win.an } }
            Behavior on scale { NumberAnimation { duration: 140 * win.an; easing.type: Easing.OutCubic } }
            Binding { target: block; property: "x"; value: block.home; when: !block.lifted; restoreMode: Binding.RestoreNone }
            Behavior on x { enabled: (po.held !== "" || po.settling) && !block.lifted; NumberAnimation { id: glide; duration: 260 * win.an; easing.type: Easing.OutCubic } }
            Row {
                anchors.centerIn: parent; spacing: 8
                Ico { d: "M8 6h.01M8 12h.01M8 18h.01M16 6h.01M16 12h.01M16 18h.01"; line: true; sz: 14; anchors.verticalCenter: parent.verticalCenter; opacity: 0.55 }
                Txt { anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, block.width - 34); text: po.labels[modelData]; pt: 9.2; font.bold: true; color: block.lifted ? win.t.on_tonal : win.t.text }
            }
            MouseArea {
                id: grab
                anchors.fill: parent; preventStealing: true; hoverEnabled: true
                cursorShape: pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
                drag.target: block; drag.axis: Drag.XAxis; drag.minimumX: 0; drag.maximumX: po.width - block.width
                onPressed: { po.over = po.preview.filter(k => po.keys.indexOf(k) >= 0).indexOf(modelData); po.held = modelData }
                onPositionChanged: if (pressed) po.over = Math.max(0, Math.min(po.keys.length - 1, Math.round(block.x / po.cell)))
                onReleased: po.drop()
                onCanceled: { po.over = -1; po.held = "" }
            }
        }
    }
}
