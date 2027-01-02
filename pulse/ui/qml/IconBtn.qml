import QtQuick
import "."

Rectangle {
    id: ib
    property alias d: g.d; property alias c: g.c; property alias line: g.line; property alias sz: g.sz
    property string tip: ""
    signal clicked
    readonly property bool hot: a.containsMouse
    implicitWidth: 44; implicitHeight: 44; radius: (Math.min(width, height) / 2) * win.round; color: a.containsMouse ? win.t.field : "transparent"
    scale: a.pressed ? 0.9 : 1
    Behavior on scale { NumberAnimation { duration: 80 } }
    Behavior on color { ColorAnimation { duration: 100 } }
    Ico { id: g; anchors.centerIn: parent; sz: 26 }
    Press { id: a; onClicked: ib.clicked() }
    Tip { visible: a.containsMouse && ib.tip !== ""; text: ib.tip }
}
