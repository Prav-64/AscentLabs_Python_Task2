import QtQuick
import QtQuick.Layouts
import "."

Column {
    property alias capture: grabber; width: parent.width; spacing: 8; visible: prefsBox.cat === 6
    Txt { visible: !prefsBox.slim; text: "Shortcuts"; pt: 14; font.bold: true }
    Txt { width: parent.width; wrapMode: Text.Wrap; pt: 9; color: t.muted; text: "Click a key, then press the new one. Backspace clears it and Esc cancels. The terminal uses the same keys." }
    Item {
        id: grabber
        property string action: ""
        onActionChanged: { win.capturing = action !== ""; if (action) forceActiveFocus() }
        Keys.onShortcutOverride: e => e.accepted = action !== ""
        Keys.onPressed: e => {
            if (!action || [Qt.Key_Shift, Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta].indexOf(e.key) >= 0) return
            e.accepted = true
            if (e.key !== Qt.Key_Escape) core.setKey(action, e.key === Qt.Key_Backspace ? 0 : e.key, e.modifiers)
            action = ""
        }
    }
    GridLayout {
        id: keyGrid
        width: parent.width
        columns: width >= 660 ? 3 : width >= 400 ? 2 : 1
        columnSpacing: 16; rowSpacing: 4
        uniformCellWidths: true
        Repeater { model: core.keyRows
            Rectangle {
                readonly property bool flashed: prefsBox.flashKey === "key:" + modelData.id
                function scrollHere() {
                    if (!flashed) return
                    Qt.callLater(() => {
                        var p = mapToItem(body, 0, 0)
                        sheet.contentY = Math.max(0, Math.min(Math.max(0, sheet.contentHeight - sheet.height), p.y - 60))
                    })
                }
                Component.onCompleted: scrollHere()
                onFlashedChanged: scrollHere()
                Layout.fillWidth: true; implicitHeight: 32; radius: 10 * win.round
                color: flashed ? Qt.alpha(win.t.accent, 0.16) : "transparent"
                border.width: flashed ? 1 : 0; border.color: Qt.alpha(win.t.accent, 0.45)
                RowLayout { anchors.fill: parent; anchors.leftMargin: 4; anchors.rightMargin: 2; spacing: 6
                    Txt { Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight; text: modelData.label; pt: 8.8 }
                    Chip { implicitHeight: 26; label: grabber.action === modelData.id ? "Press…" : modelData.keys || "Not set"
                        bg: grabber.action === modelData.id ? t.accent : t.field; fg: grabber.action === modelData.id ? t.on_accent : t.text
                        onClicked: grabber.action = modelData.id } } } } }
}
