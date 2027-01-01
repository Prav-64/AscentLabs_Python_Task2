import QtQuick
import "."

Rectangle {
    id: wb
    property string d; property string tip; property color over: Qt.alpha(win.t.text, 0.1)
    signal clicked
    width: 46; height: win.bar; color: wm.containsMouse ? over : "transparent"
    Ico { anchors.centerIn: parent; sz: 16; line: true; d: wb.d }
    Press { id: wm; cursorShape: Qt.ArrowCursor; onClicked: wb.clicked() }
    Tip { visible: wm.containsMouse; text: wb.tip }
}
