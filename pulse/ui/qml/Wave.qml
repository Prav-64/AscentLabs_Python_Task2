import QtQuick
import "."

Item {
    id: wv
    property bool live
    property real phase: 0
    property real run: live ? 1 : 0
    Behavior on run { NumberAnimation { duration: 280 * win.an; easing.type: Easing.InOutQuad } }
    width: 19; height: 18
    opacity: 1 - (1 - run) * 0.25 * (1 - Math.cos(phase * 2))
    property real owed: 0
    Connections {
        target: win
        enabled: wv.visible && wv.live && !win.nogpu && win.an > 0.01
        // these would redraw the whole player, so they step slower while the visualizer has its own window
        function onTick(dt) {
            wv.owed += dt
            if (wv.owed < 0.066) return
            wv.phase = (wv.phase + 2 * Math.PI * wv.owed / 2.4) % (2 * Math.PI)
            wv.owed = 0
        }
    }
    Repeater { model: 4
        Rectangle {
            readonly property real beat: 4 + 14 * Math.pow(Math.sin(wv.phase * [3, 4, 2, 5][index] + index * 1.3), 2)
            width: 4 - wv.run; radius: 1.5
            x: (index < 2 ? 3 : 12) * (1 - wv.run) + index * 5.33 * wv.run
            height: 14 * (1 - wv.run) + beat * wv.run
            y: (wv.height - height) / 2
            color: "white"
        }
    }
}
