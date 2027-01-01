import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: view
    property int pad: 12
    spacing: 8
    RowLayout {
        Layout.fillWidth: true; Layout.leftMargin: 6; spacing: 6
        Txt { Layout.fillWidth: true; Layout.minimumWidth: 0; text: s.count; pt: 8.5; color: t.muted; elide: Text.ElideRight }
        Chip { visible: !!s.radioArtist && !s.radioSaved; label: "Save"; bg: t.accent; fg: t.on_accent; tip: "Save artist radio as a playlist"; onClicked: core.saveArtistRadio() }
        Chip { visible: !!s.radioArtist; label: "✕"; bg: t.tonal; fg: t.on_tonal; tip: s.radioSaved ? "Close radio" : "Close radio (unsaved songs cleared from cache)"
            onClicked: {
                if (s.radioSaved) core.stopArtistRadio()
                else win.confirmBox.ask("Close " + s.radioArtist + " radio? Unsaved cached radio songs will be cleared.", () => core.stopArtistRadio())
            } }
    }
    List {
        id: sideQueue
        Layout.fillHeight: true; Layout.fillWidth: true; Layout.rightMargin: -view.pad; gutter: view.pad
        muted: win.covered; model: core.tracks; reuseItems: true
        function follow() {
            if (!visible || s.index < 0 || s.index >= count) return
            positionViewAtIndex(s.index, ListView.Center)
        }
        onVisibleChanged: if (visible) Qt.callLater(follow)
        onCountChanged: Qt.callLater(follow)
        delegate: Song {
            id: row; d: model; active: index === s.index; blocked: win.covered
            onClicked: core.act("play", index)
            onAsk: {
                var p = row.mapToItem(null, row.width / 2, row.height)
                menu.show([["Play now", "play", index], ["Play next", "soon", index], ["Move up", "up", index], ["Move down", "down", index], ["Remove", "del", index]].concat(menu.about(model.title, model.artist)), p.x, p.y)
            }
        }
    }
}
