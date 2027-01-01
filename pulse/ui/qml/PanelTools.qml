import QtQuick
import "."

Item {
    id: pt
    property var spots
    readonly property var shown: win.order.filter(n => spots[n].w > 0)
    // its own lane above the panels, so a handle never sits on the speed or volume controls
    readonly property real strip: Math.round(win.unit * 1.1)
    property string held: ""
    property string over: ""
    function panelAt(x) { return shown.find(n => x >= spots[n].x && x <= spots[n].x + spots[n].w) || "" }

    Repeater {
        model: pt.shown.length - 1
        MouseArea {
            id: edge
            readonly property string before: pt.shown[index]
            readonly property string after: pt.shown[index + 1]
            readonly property bool forSide: before === "side" || after === "side"
            readonly property int way: (forSide ? before === "side" : before === "player") ? 1 : -1
            property real from: 0
            property real start: 0
            property bool awake: false
            function stir() { awake = true; doze.restart() }
            x: pt.spots[before].x + pt.spots[before].w; y: pt.strip; width: 12; height: pt.height - pt.strip
            hoverEnabled: true; preventStealing: true; cursorShape: Qt.SplitHCursor
            onEntered: stir()
            onExited: awake = false
            onPressed: m => {
                from = mapToItem(pt, m.x, 0).x
                start = forSide ? win.shelf : pt.spots.player.w
            }
            onPositionChanged: m => {
                stir()
                if (!pressed) return
                var size = start + way * (mapToItem(pt, m.x, 0).x - from)
                if (forSide) win.dragSide = Math.max(0.16, Math.min(0.32, size / win.width))
                else win.dragPlayer = Math.max(0.3, Math.min(0.68, size / (pt.width - win.shelf - 12)))
            }
            onReleased: {
                if (win.dragSide >= 0) core.setPref("side_share", win.dragSide)
                if (win.dragPlayer >= 0) core.setPref("player_share", win.dragPlayer)
                win.dragSide = -1
                win.dragPlayer = -1
                stir()
            }
            onDoubleClicked: core.restore([forSide ? "side_share" : "player_share"])
            Timer { id: doze; interval: 1200; onTriggered: if (!edge.pressed) edge.awake = false }
            Rectangle {
                anchors.centerIn: parent; width: 4; radius: 2; height: edge.pressed ? parent.height - 24 : 56; color: win.t.accent
                opacity: edge.pressed ? 0.9 : edge.awake ? 0.6 : 0
                Behavior on opacity { NumberAnimation { duration: 180 * win.an } }
                Behavior on height { NumberAnimation { duration: 180 * win.an; easing.type: Easing.OutCubic } }
            }
        }
    }

    Rectangle {
        readonly property var spot: pt.spots[pt.over || "player"]
        x: spot.x; y: pt.strip; width: spot.w; height: pt.height - pt.strip; radius: 22 * win.round
        color: Qt.alpha(win.t.accent, 0.12); border.width: 2; border.color: win.t.accent
        opacity: pt.held !== "" && pt.over !== pt.held ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 140 * win.an } }
    }

    Repeater {
        model: pt.shown.length
        MouseArea {
            id: handle
            readonly property string name: pt.shown[index]
            property bool awake: false
            function stir() { awake = true; doze.restart() }
            property real from: 0
            property real pull: 0
            x: pt.spots[name].x + (pt.spots[name].w - width) / 2; width: Math.min(win.unit * 5, pt.spots[name].w * 0.3); height: pt.strip
            hoverEnabled: true; preventStealing: true
            cursorShape: !awake ? Qt.ArrowCursor : pressed ? Qt.ClosedHandCursor : Qt.OpenHandCursor
            onEntered: stir()
            onExited: if (!pressed) awake = false
            onPressed: m => { stir(); from = mapToItem(pt, m.x, 0).x }
            onPositionChanged: m => {
                stir()
                if (!pressed) return
                pull = mapToItem(pt, m.x, 0).x - from
                pt.held = name
                pt.over = pt.panelAt(from + pull) || pt.over
            }
            onReleased: {
                var a = pt.held, b = pt.over
                pull = 0
                pt.held = ""
                pt.over = ""
                stir()
                if (a && b && a !== b) {
                    var order = win.order.slice()
                    order[win.order.indexOf(a)] = b
                    order[win.order.indexOf(b)] = a
                    win.arrange(order.join(","))
                }
            }
            onCanceled: { pull = 0; pt.held = ""; pt.over = ""; awake = false }
            Timer { id: doze; interval: 1200; onTriggered: if (!handle.pressed) handle.awake = false }
            // a thin line like the resize handle
            Rectangle {
                x: (parent.width - width) / 2 + handle.pull; anchors.verticalCenter: parent.verticalCenter
                width: Math.min(56, parent.width); height: 4; radius: 2; color: win.t.accent
                opacity: handle.pressed ? 0.9 : handle.awake ? 0.5 : 0
                Behavior on opacity { NumberAnimation { duration: 180 * win.an } }
            }
        }
    }
}
