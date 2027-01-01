import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Layouts
import "."

Item {
    id: dl
    readonly property bool flashed: prefsBox.flashKey === dl.key
    function scrollHere() {
        if (!flashed) return
        Qt.callLater(() => {
            var p = dl.mapToItem(body, 0, 0)
            sheet.contentY = Math.max(0, Math.min(Math.max(0, sheet.contentHeight - sheet.height), p.y - 60))
        })
    }
    Component.onCompleted: scrollHere()
    onFlashedChanged: scrollHere()
    Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
        color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
        opacity: dl.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
    property string title; property string key; property real lo: 0; property real hi: 1
    property string tip: ""
    property real full: 1
    property real rowH: 46
    property bool held: false
    property point at
    readonly property string shown: hi > 2 ? Math.round(track.value) + " px" : Math.round(track.value / full * 100) + "%"
    readonly property real side: Math.min(200, width * 0.36)
    TextMetrics { id: titleMetrics; font.family: win.t.font; font.pointSize: 10 * win.k; text: dl.title }
    readonly property real stableHead: Math.ceil(titleMetrics.advanceWidth) + 68
    readonly property bool stacked: stableHead + 110 > width
    width: parent.width; height: implicitHeight; implicitHeight: stacked ? 68 : rowH
    Row { id: head; spacing: 6; height: 22; y: dl.stacked ? 4 : Math.round((dl.height - height) / 2)
        Txt { text: dl.title; pt: 10; color: win.t.text; anchors.verticalCenter: parent.verticalCenter }
        Info { tip: dl.tip + (core.costs[dl.key] ? " " + core.costs[dl.key] : ""); anchors.verticalCenter: parent.verticalCenter }
        Undo { key: dl.key } }
    Txt { anchors.right: parent.right; y: dl.stacked ? 6 : Math.round((dl.height - height) / 2); text: dl.shown; pt: 8.5; color: win.t.dim }
    Bar {
        id: track
        x: dl.stacked ? 0 : Math.max(dl.side, dl.stableHead)
        width: dl.stacked ? dl.width : Math.max(40, dl.width - x - 52)
        y: dl.stacked ? 30 : Math.round((dl.height - height) / 2)
        from: dl.lo; to: dl.hi
        Binding on value { when: !track.pressed; value: win.t[dl.key]; restoreMode: Binding.RestoreNone }
        onMoved: core.slide(dl.key, value)
        onPressedChanged: {
            if (pressed) dl.at = dl.mapToItem(Overlay.overlay, 0, 0)
            dl.held = win.peek = pressed && win.t.live_view
        }
        Component.onDestruction: if (pressed || dl.held) win.peek = false
    }
    Loader {
        parent: dl.Overlay.overlay; z: 1000; active: dl.held
        x: dl.at.x - 16; y: dl.at.y + dl.height - height + 10
        width: dl.width + 32; height: 76
        sourceComponent: Item {
            Rectangle {
                anchors.fill: parent; radius: 18 * win.round; color: win.t.bg
                layer.enabled: !win.nogpu && win.t.fx_quality === "High"
                layer.effect: MultiEffect { shadowEnabled: true; shadowColor: "#e6000000"; shadowBlur: 1; blurMax: 24 }
            }
            // low-res capture keeps the frosted pill smooth while dragging
            ShaderEffectSource {
                id: behind; visible: false; width: parent.width; height: parent.height
                textureSize: Qt.size(Math.max(1, Math.min(128, Math.ceil(width / 4))), Math.max(1, Math.min(32, Math.ceil(height / 4))))
                sourceItem: win.nogpu || win.t.fx_quality !== "High" ? null : main
                sourceRect: Qt.rect(parent.parent.x - main.x, parent.parent.y - main.y, width, height)
            }
            Rectangle { id: shape; anchors.fill: parent; radius: 18 * win.round; visible: false; layer.enabled: !win.nogpu && win.t.fx_quality === "High" }
            MultiEffect { anchors.fill: parent; visible: !win.nogpu && win.t.fx_quality === "High"; source: behind; autoPaddingEnabled: false
                blurEnabled: true; blur: 0.6; blurMax: 24; maskEnabled: true; maskSource: shape }
            Rectangle { anchors.fill: parent; radius: 18 * win.round; color: Qt.alpha(win.t.card, win.nogpu || win.t.fx_quality !== "High" ? 0.94 : 0.72); border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
            Txt { x: 16; y: 12; text: dl.title; pt: 10; font.bold: true; color: win.t.text }
            Txt { anchors.right: parent.right; anchors.rightMargin: 16; y: 10; text: dl.shown; pt: 12; font.bold: true; color: win.t.accent }
            // match the hidden slider's x and width so the thumb follows the pointer
            Bar { x: 16 + track.x; width: track.width; anchors.bottom: parent.bottom; anchors.bottomMargin: 10; from: dl.lo; to: dl.hi; value: track.value; enabled: false }
        }
    }
}
