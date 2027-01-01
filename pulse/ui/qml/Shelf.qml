import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: shelf
    spacing: 10
    property var items: []
    function reload() { items = core.playlists() }
    readonly property string count: s.count
    onCountChanged: Qt.callLater(reload)
    Component.onCompleted: reload()
    Connections { target: core; function onListsChanged() { shelf.reload() } }
    List {
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.rightMargin: -12; gutter: 12; spacing: 6; corner: false
        muted: win.covered; model: shelf.items
        delegate: PlaylistRow { width: ListView.view.width - ListView.view.gutter; pl: modelData; onPicked: win.listOp("open", pl.name) }
    }
    PlaylistAdd { Layout.fillWidth: true }
}
