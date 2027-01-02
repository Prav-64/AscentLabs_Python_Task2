import QtQuick
import QtQuick.Controls.Basic
import "."

Rectangle {
    id: sg
    property var names; property int at
    signal picked(int i)
    property bool tearable: false
    signal torn(int i, string side)
    property int pulling: -1
    property point dragPos
    function sideAt(x) {
        var host = sg.Overlay.overlay && sg.Overlay.overlay.parent ? sg.Overlay.overlay.parent : sg.Overlay.overlay
        return host && x >= host.width / 2 ? "right" : "left"
    }
    implicitHeight: 36; implicitWidth: 180; radius: (18) * win.round; color: win.t.field
    Rectangle { visible: sg.at >= 0; property real pos: sg.at; x: 3 + pos * width; y: 3; width: (sg.width - 6) / sg.names.length; height: 30; radius: (15) * win.round; color: win.t.tonal
        Behavior on pos { NumberAnimation { duration: 160 * win.an; easing.type: Easing.OutCubic } } }
    Row { x: 3; height: parent.height
        Repeater { model: sg.names
            Txt { width: (sg.width - 6) / sg.names.length; height: sg.height; leftPadding: 6; rightPadding: 6; horizontalAlignment: Text.AlignHCenter; text: modelData; pt: 9.2; fontSizeMode: Text.HorizontalFit; minimumPointSize: 7; font.bold: true
                color: index === sg.at ? win.t.on_tonal : win.t.muted
                Press {
                    property point from
                    property bool pulled: false
                    preventStealing: sg.tearable
                    cursorShape: pulled ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                    onPressed: m => { from = Qt.point(m.x, m.y); pulled = false }
                    onPositionChanged: m => {
                        if (!pressed || !sg.tearable) return
                        pulled = Math.hypot(m.x - from.x, m.y - from.y) > sg.height
                        if (pulled) {
                            sg.dragPos = mapToItem(Overlay.overlay, m.x, m.y)
                            sg.pulling = index
                        } else {
                            sg.pulling = -1
                        }
                    }
                    onCanceled: { sg.pulling = -1; pulled = false }
                    onReleased: m => {
                        var wasPulled = pulled
                        var endPos = mapToItem(Overlay.overlay, m.x, m.y)
                        sg.dragPos = endPos
                        sg.pulling = -1
                        pulled = false
                        if (wasPulled) sg.torn(index, sg.sideAt(endPos.x))
                    }
                    onClicked: if (!pulled) sg.picked(index)
                } } } }
    // follows the pointer while a tab is being dragged out
    Rectangle {
        parent: sg.Overlay.overlay; visible: sg.pulling >= 0 && !!parent; z: 1000
        x: parent ? Math.max(8, Math.min(parent.width - width - 8, sg.dragPos.x - width / 2)) : 0
        y: parent ? Math.max(8, Math.min(parent.height - height - 8, sg.dragPos.y - height - 10)) : 0
        width: tag.implicitWidth + 28; height: 32; radius: 16 * win.round; color: win.t.accent
        Txt { id: tag; anchors.centerIn: parent; text: sg.pulling >= 0 ? "Dock " + sg.names[sg.pulling] + (sg.sideAt(sg.dragPos.x) === "right" ? " → right" : " ← left") : ""; pt: 9; font.bold: true; color: win.t.bg }
    }
}
