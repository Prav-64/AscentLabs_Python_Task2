import QtQuick
import "."

Rectangle {
    id: tg
    property string label; property bool on; property string d; property string tip
    signal clicked
    implicitWidth: row.implicitWidth + 24; width: implicitWidth; implicitHeight: 32; radius: (16) * win.round; color: on ? win.t.tonal : win.t.field
    Behavior on color { ColorAnimation { duration: 160 } }
    Row { id: row; anchors.centerIn: parent; spacing: 6
        Ico { d: tg.d; sz: 15; line: true; c: tg.on ? win.t.accent : win.t.dim; anchors.verticalCenter: parent.verticalCenter }
        Txt { text: tg.label; pt: 8.4; font.bold: true; color: tg.on ? win.t.text : win.t.dim } }
    Press { id: tm2; onClicked: tg.clicked() }
    Tip { text: tg.tip; visible: tm2.containsMouse && tg.tip !== "" }
}
