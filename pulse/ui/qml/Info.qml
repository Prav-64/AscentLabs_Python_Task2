import QtQuick
import "."

Rectangle {
    property string tip
    width: 16; height: 16; radius: 8; color: win.t.field; visible: tip !== ""
    Txt { anchors.centerIn: parent; text: "i"; pt: 7.5; font.bold: true; color: win.t.muted }
    Press { id: hint; anchors.margins: -5; cursorShape: Qt.WhatsThisCursor }
    Tip { visible: hint.containsMouse; text: parent.tip }
}
