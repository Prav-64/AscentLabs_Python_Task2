import QtQuick
import QtQuick.Controls.Basic
import "."

Slider {
    id: c
    property real buf: 0
    property bool busy: false
    property real shown: buf
    Behavior on shown { NumberAnimation { duration: 180 } }
    implicitHeight: 22; padding: 0
    hoverEnabled: true
    readonly property bool hot: hovered || pressed
    background: Rectangle { x: 6; y: c.height / 2 - height / 2; width: c.width - 12; height: c.hot ? 6 : 4; radius: height / 2 * win.round; color: win.t.line
        Behavior on height { NumberAnimation { duration: 100 } }
        Rectangle { width: c.shown * parent.width; height: parent.height; radius: parent.radius; color: Qt.alpha(win.t.text, 0.3) }
        Rectangle { visible: c.busy; width: 46; height: parent.height; radius: parent.radius; color: win.t.text
            NumberAnimation on x { running: c.busy && c.visible && !win.quiet; loops: Animation.Infinite; from: 0; to: Math.max(0, c.width - 58); duration: 900; easing.type: Easing.InOutSine } }
        Rectangle { width: c.visualPosition * parent.width; height: parent.height; radius: parent.radius; color: win.t.accent } }
    handle: Rectangle { x: c.visualPosition * (c.width - width); y: c.height / 2 - height / 2; width: c.pressed ? 16 : c.hot ? 14 : 11; height: width; radius: width / 2 * win.round; color: win.t.accent
        Behavior on width { NumberAnimation { duration: 100 } }
        Rectangle { z: -1; anchors.centerIn: parent; width: parent.width + 10; height: width; radius: width / 2 * win.round; color: Qt.alpha(win.t.accent, 0.22); visible: c.hot } }
}
