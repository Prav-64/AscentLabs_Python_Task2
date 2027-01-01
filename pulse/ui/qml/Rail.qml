import QtQuick
import QtQuick.Controls.Basic
import "."

ScrollBar {
    id: rl
    anchors.right: parent ? parent.right : undefined
    property real inset: Math.max(2, 13 * win.round - 8)
    width: 12; padding: 0; topPadding: 18 + inset; bottomPadding: 18 + inset; minimumSize: 0.12; z: 6
    policy: size < 0.999 ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff
    background: Item {}
    contentItem: Item { implicitWidth: 6
        Rectangle { anchors.horizontalCenter: parent.horizontalCenter; height: parent.height; width: rl.hovered || rl.pressed ? 6 : 4; radius: width / 2 * win.round
            color: rl.pressed ? win.t.accent : Qt.alpha(win.t.text, rl.hovered ? 0.55 : 0.28)
            Behavior on width { NumberAnimation { duration: 100 } } } }
}
