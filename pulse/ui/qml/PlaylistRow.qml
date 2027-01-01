import QtQuick
import QtQuick.Layouts
import "."

Rectangle {
    id: row
    property var pl
    signal picked
    function options() {
        var p = more.mapToItem(null, 0, more.height)
        menu.show([["Open", "pl:open", pl.name], ["Rename", "pl:rename", pl.name], ["Duplicate", "pl:duplicate", pl.name],
                   ["Export…", "pl:formats", pl.name], ["Delete", "pl:delete", pl.name]], p.x, p.y)
    }
    height: 76; radius: 14 * win.round; color: pl.open ? win.t.tonal : win.t.field
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.LeftButton | Qt.RightButton; cursorShape: Qt.PointingHandCursor
        onClicked: m => { if (m.button === Qt.RightButton) row.options(); else row.picked() } }
    RowLayout {
        anchors.fill: parent; anchors.margins: 8; spacing: 12
        Collage { Layout.preferredWidth: 60; Layout.preferredHeight: 60; radius: 10 * win.round; arts: row.pl.arts }
        ColumnLayout { Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
            Marquee { Layout.fillWidth: true; text: row.pl.name; bold: true }
            Txt { Layout.fillWidth: true; text: row.pl.count + " songs"; pt: 8.5; color: win.t.muted } }
        IconBtn { id: more; implicitWidth: 32; implicitHeight: 32; sz: 20; line: true; d: "M12 6h.01M12 12h.01M12 18h.01"; tip: "Playlist options"; onClicked: row.options() }
    }
}
