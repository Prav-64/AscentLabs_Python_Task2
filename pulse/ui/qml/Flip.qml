import QtQuick
import "."

Rectangle {
    id: f
    property bool on
    signal flipped
    implicitWidth: 46; implicitHeight: 26; radius: 13 * win.round; activeFocusOnTab: true
    color: on ? win.t.accent : win.t.line; border.width: activeFocus ? 2 : 0; border.color: win.t.text
    Behavior on color { ColorAnimation { duration: 140 * win.an } }
    Rectangle { x: f.on ? f.width - width - 3 : 3; y: 3; width: 20; height: 20; radius: 10 * win.round; color: f.on ? win.t.on_accent : win.t.muted
        Behavior on x { NumberAnimation { duration: 140 * win.an; easing.type: Easing.OutCubic } } }
    Keys.onSpacePressed: f.flipped()
    Press { onClicked: f.flipped() }
}
