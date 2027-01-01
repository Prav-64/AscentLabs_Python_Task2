import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: plBox; focus: true; objectName: "plBox"
    property var items: []
    function reload() { items = core.playlists() }
    onAboutToShow: reload()
    Connections { target: core; function onListsChanged() { if (plBox.visible) plBox.reload() } }
    modal: true; anchors.centerIn: Overlay.overlay; width: Math.min(460, win.width - 24); height: Math.min(500, win.height - win.bar - (win.height < 320 ? 12 : 28)); padding: win.height < 320 ? 10 : 18
    Overlay.modal: Rectangle { color: "#90000000" }
    background: Rectangle { radius: (22) * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: ColumnLayout {
        spacing: win.height < 320 ? 6 : 10
        Txt { visible: win.height >= 320; text: "Playlists"; pt: 14; font.bold: true }
        PlaylistAdd { Layout.fillWidth: true }
        List { Layout.fillWidth: true; Layout.fillHeight: true; Layout.rightMargin: -plBox.rightPadding; gutter: plBox.rightPadding; model: plBox.items; spacing: 6
            delegate: PlaylistRow { width: ListView.view.width - ListView.view.gutter; pl: modelData; onPicked: win.listOp("open", pl.name) } }
    }
}
