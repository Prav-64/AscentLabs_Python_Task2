import QtQuick
import QtQuick.Controls.Basic
import "."

TextField {
    implicitHeight: 36; leftPadding: 14; rightPadding: 14
    color: win.t.text; placeholderTextColor: win.t.muted; font.family: win.t.font; font.pointSize: 9.8 * win.k
    background: Rectangle { radius: 18 * win.round; color: win.t.field; border.width: parent.activeFocus ? 1 : 0; border.color: win.t.accent }
}
