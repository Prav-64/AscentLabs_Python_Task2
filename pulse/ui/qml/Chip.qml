import QtQuick
import "."

Rectangle {
    id: ch
    property string tip: ""
    property string label: ""; property color bg: win.t.field; property color fg: win.t.text
    property string iconD: ""; property bool iconLine: true; property real iconSz: 13; property bool iconAfter: false
    signal clicked
    implicitWidth: Math.max(iconD && !label ? 28 : 0, row.implicitWidth + (label ? 24 : 12)); implicitHeight: Math.max(32, row.implicitHeight + 12); radius: (height / 2) * win.round
    color: a.containsMouse ? Qt.lighter(bg, 1.18) : bg
    scale: a.pressed ? 0.95 : 1
    Behavior on scale { NumberAnimation { duration: 80 } }
    Behavior on color { ColorAnimation { duration: 100 } }
    Row {
        id: row; anchors.centerIn: parent; spacing: ch.label && ch.iconD ? 6 : 0
        Ico { visible: !!ch.iconD && !ch.iconAfter; anchors.verticalCenter: parent.verticalCenter; d: ch.iconD; line: ch.iconLine; sz: ch.iconSz; c: ch.fg }
        Txt { id: lb; visible: !!ch.label; anchors.verticalCenter: parent.verticalCenter; width: Math.min(implicitWidth, Math.max(0, ch.width - (ch.iconD ? ch.iconSz + 16 : 8))); horizontalAlignment: Text.AlignHCenter; text: ch.label; color: ch.fg; pt: 8.8; font.bold: true }
        Ico { visible: !!ch.iconD && ch.iconAfter; anchors.verticalCenter: parent.verticalCenter; d: ch.iconD; line: ch.iconLine; sz: ch.iconSz; c: ch.fg }
    }
    Press { id: a; onClicked: ch.clicked() }
    Tip { visible: a.containsMouse && ch.tip !== ""; text: ch.tip }
}
