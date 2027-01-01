import QtQuick
import "."

Rectangle {
    implicitWidth: 16; implicitHeight: 16; radius: 4 * win.round; color: Qt.alpha(win.t.text, 0.16)
    Ico { anchors.centerIn: parent; sz: 16; c: win.t.text; d: "M8 6h8v2.5h-5.3v2.3H15v2.4h-4.3v2.3H16V18H8z" }
}
