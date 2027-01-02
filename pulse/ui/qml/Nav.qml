import QtQuick
import "."

Item {
    id: nv
    property Flickable view
    property bool corner: true
    property real gutter: 12
    property real inset: Math.max(2, 13 * win.round - 8)
    property bool awake: false
    function stir() {
        awake = true
        doze.restart()
    }
    signal moved
    parent: view; anchors.fill: parent; z: 7
    visible: !!win.t.scroll_btns && (view ? view.contentHeight > view.height + 1 : false)
    Timer { id: doze; interval: 1200; onTriggered: {
        if (!vh.hovered && !upBtn.hot && !dnBtn.hot && !upArrow.containsMouse && !dnArrow.containsMouse && !upArrow.pressed && !dnArrow.pressed) nv.awake = false
        else if (upBtn.hot || dnBtn.hot || upArrow.containsMouse || dnArrow.containsMouse || upArrow.pressed || dnArrow.pressed) doze.restart()
    } }
    Connections { target: nv.view; enabled: nv.visible; function onContentYChanged() { nv.stir() } }
    NumberAnimation { id: slide; target: nv.view; property: "contentY"; duration: 220 * win.an; easing.type: Easing.OutCubic }
    function limit(y) { return Math.max(view.originY, Math.min(view.originY + view.contentHeight - view.height, y)) }
    function run(from, to) {
        slide.stop()
        if (win.an <= 0.01) { view.contentY = to; return }
        view.contentY = from; slide.from = from; slide.to = to; slide.start()
    }
    function step(dir) {
        moved(); stir()
        var aim = slide.running ? slide.to : view.contentY
        run(view.contentY, limit(aim + dir * Math.max(60, view.height * 0.45)))
    }
    function jump(end) {
        moved(); stir(); slide.stop()
        var from = view.contentY
        if (view.positionViewAtEnd) end ? view.positionViewAtEnd() : view.positionViewAtBeginning()
        else view.contentY = limit(end ? 1e9 : -1e9)
        run(from, view.contentY)
    }
    // Attach to view instead of this z:7 overlay so child delegates keep receiving hover.
    HoverHandler {
        id: vh
        parent: nv.view
        enabled: nv.visible
        onHoveredChanged: if (hovered) nv.stir(); else doze.restart()
        onPointChanged: nv.stir()
    }
    Item {
        x: nv.width - Math.max(width, nv.gutter / 2 + width / 2); y: nv.inset; width: 12; height: 16
        opacity: nv.awake ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 * win.an } }
        Ico { anchors.centerIn: parent; sz: 12; line: true; c: upArrow.containsMouse ? win.t.accent : win.t.muted; d: "M5 15l7-7 7 7" }
        Press { id: upArrow; onPressed: nv.step(-1) }
        Timer { interval: 260; repeat: true; running: upArrow.pressed; onTriggered: nv.step(-1) }
    }
    Item {
        x: nv.width - Math.max(width, nv.gutter / 2 + width / 2); y: nv.height - height - nv.inset; width: 12; height: 16
        opacity: nv.awake ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 * win.an } }
        Ico { anchors.centerIn: parent; sz: 12; line: true; c: dnArrow.containsMouse ? win.t.accent : win.t.muted; d: "M5 9l7 7 7-7" }
        Press { id: dnArrow; onPressed: nv.step(1) }
        Timer { interval: 260; repeat: true; running: dnArrow.pressed; onTriggered: nv.step(1) }
    }
    Column {
        anchors.right: parent.right; anchors.rightMargin: nv.gutter + 8; anchors.bottom: parent.bottom; anchors.bottomMargin: Math.max(8, nv.inset); spacing: 6
        opacity: nv.corner && nv.awake ? 1 : 0; visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: 160 * win.an } }
        IconBtn { id: upBtn; visible: !!nv.view && !nv.view.atYBeginning; implicitWidth: 30; implicitHeight: 30; sz: 16; line: true; color: hot ? win.t.tonal : win.t.field
            d: "M6 6h12M7 17l5-5 5 5"; tip: "Jump to top"; onClicked: nv.jump(false) }
        IconBtn { id: dnBtn; visible: !!nv.view && !nv.view.atYEnd; implicitWidth: 30; implicitHeight: 30; sz: 16; line: true; color: hot ? win.t.tonal : win.t.field
            d: "M6 18h12M7 7l5 5 5-5"; tip: "Jump to bottom"; onClicked: nv.jump(true) }
    }
}
