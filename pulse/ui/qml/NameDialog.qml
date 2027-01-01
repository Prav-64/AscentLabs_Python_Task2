import QtQuick
import QtQuick.Controls.Basic
import "."

Popup {
    id: nameBox
    property string old
    function ask(name) { old = name; field.text = name; open(); field.selectAll(); field.forceActiveFocus() }
    function accept() { core.renameList(old, field.text); close() }
    modal: true; focus: true; anchors.centerIn: Overlay.overlay; width: Math.min(360, win.width - 24); padding: 18
    Overlay.modal: Rectangle { color: "#60000000" }
    background: Rectangle { radius: 22 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: Column {
        spacing: 14
        Txt { text: "Rename playlist"; pt: 12; font.bold: true }
        Field { id: field; width: parent.width; onAccepted: nameBox.accept() }
        Row { spacing: 8
            Chip { label: "Cancel"; onClicked: nameBox.close() }
            Chip { label: "Rename"; bg: win.t.accent; fg: win.t.on_accent; onClicked: nameBox.accept() } }
    }
}
