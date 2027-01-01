import QtQuick
import QtQuick.Controls.Basic
import "."

Popup {
    id: sure
    property string text
    property var action
    function ask(message, run) { text = message; action = run; open() }
    onClosed: action = null
    Component.onCompleted: win.confirmBox = sure
    parent: Overlay.overlay; anchors.centerIn: parent; z: 10; modal: true; focus: true
    width: Math.min(380, win.width - 24); padding: 18
    background: Rectangle { radius: 22 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: Column {
        spacing: 14
        Txt { width: parent.width; wrapMode: Text.Wrap; text: sure.text }
        Row {
            spacing: 8
            Chip { label: "Cancel"; onClicked: sure.close() }
            Chip { label: "Confirm"; bg: win.t.accent; fg: win.t.on_accent; onClicked: { var fn = sure.action; sure.action = null; sure.close(); if (fn) fn() } }
        }
    }
}
