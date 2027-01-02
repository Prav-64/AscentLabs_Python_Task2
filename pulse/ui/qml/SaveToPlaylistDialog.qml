import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: dlg; focus: true; objectName: "saveToPlBox"
    property var items: []
    property bool creating: false
    function reload() { items = core.playlists() }
    onAboutToShow: { creating = false; newName.text = ""; reload() }
    Connections { target: core; function onListsChanged() { if (dlg.visible) dlg.reload() } }
    modal: true; anchors.centerIn: Overlay.overlay
    width: Math.min(440, win.width - 24)
    height: Math.min(540, win.height - win.bar - (win.height < 320 ? 12 : 28))
    padding: win.height < 320 ? 10 : 18
    Overlay.modal: Rectangle { color: "#90000000" }
    background: Rectangle { radius: 22 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: ColumnLayout {
        spacing: win.height < 320 ? 6 : 12
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Txt { Layout.fillWidth: true; text: "Save to playlist"; pt: 14; font.bold: true }
            Chip { implicitWidth: 32; implicitHeight: 32; label: "✕"; tip: "Close"; onClicked: dlg.close() }
        }
        ColumnLayout {
            visible: dlg.items.length > 0 && win.height >= 360
            Layout.fillWidth: true; spacing: 8
            Txt { text: "Recent"; pt: 9.5; font.bold: true; color: win.t.muted }
            RowLayout {
                Layout.fillWidth: true; spacing: 10
                Repeater {
                    model: dlg.items.slice(0, 4)
                    Rectangle {
                        Layout.fillWidth: true; Layout.preferredHeight: 112
                        radius: 14 * win.round
                        color: tileHover.containsMouse ? win.t.tonal : win.t.field
                        Press { id: tileHover; onClicked: { core.addCurrentToList(modelData.name); dlg.close() } }
                        ColumnLayout {
                            anchors.fill: parent; anchors.margins: 6; spacing: 4
                            Collage { Layout.alignment: Qt.AlignHCenter; Layout.preferredWidth: 58; Layout.preferredHeight: 58; radius: 10 * win.round; arts: modelData.arts }
                            Txt { Layout.fillWidth: true; text: modelData.name; pt: 8.5; font.bold: true; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter }
                            Txt { Layout.fillWidth: true; text: modelData.count + (modelData.count === 1 ? " song" : " songs"); pt: 7.5; color: win.t.muted; horizontalAlignment: Text.AlignHCenter }
                        }
                    }
                }
            }
        }
        Txt { visible: dlg.items.length > 0 && win.height >= 320; text: "All playlists"; pt: 9.5; font.bold: true; color: win.t.muted }
        List {
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.rightMargin: -dlg.rightPadding; gutter: dlg.rightPadding
            model: dlg.items; spacing: 6
            delegate: Rectangle {
                width: ListView.view.width - ListView.view.gutter; height: 60
                radius: 14 * win.round; color: rowPress.containsMouse ? win.t.tonal : win.t.field
                Press { id: rowPress; onClicked: { core.addCurrentToList(modelData.name); dlg.close() } }
                RowLayout {
                    anchors.fill: parent; anchors.margins: 8; spacing: 12
                    Collage { Layout.preferredWidth: 44; Layout.preferredHeight: 44; radius: 8 * win.round; arts: modelData.arts }
                    ColumnLayout {
                        Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
                        Txt { Layout.fillWidth: true; text: modelData.name; font.bold: true; elide: Text.ElideRight }
                        Txt { Layout.fillWidth: true; text: modelData.count + (modelData.count === 1 ? " song" : " songs"); pt: 8; color: win.t.muted }
                    }
                    Ico { sz: 18; line: true; c: win.t.muted; d: "M12 5v14M5 12h14" }
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Field {
                id: newName; visible: dlg.creating
                Layout.fillWidth: true; Layout.minimumWidth: 0
                placeholderText: "New playlist name…"
                onAccepted: {
                    var nm = text.trim()
                    if (!nm) return
                    core.addCurrentToList(nm)
                    text = ""; dlg.creating = false; dlg.close()
                }
            }
            Chip {
                visible: dlg.creating
                label: "Save"; bg: win.t.accent; fg: win.t.on_accent
                onClicked: {
                    var nm = newName.text.trim()
                    if (!nm) return
                    core.addCurrentToList(nm)
                    newName.text = ""; dlg.creating = false; dlg.close()
                }
            }
            Item { visible: !dlg.creating; Layout.fillWidth: true }
            Chip {
                visible: !dlg.creating
                label: "New playlist"; iconD: "M12 5v14M5 12h14"; iconSz: 16
                bg: win.t.accent; fg: win.t.on_accent
                tip: "Create a new playlist and save this song to it."
                onClicked: { dlg.creating = true; Qt.callLater(() => newName.forceActiveFocus()) }
            }
        }
    }
}
