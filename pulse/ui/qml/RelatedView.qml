import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: view
    property int pad: 12
    property int replies: 0
    property string lastSong: s.uid
    onLastSongChanged: replies = 0
    Connections { target: core; function onRelatedChanged() { view.replies++ } }
    spacing: 9
    RowLayout {
        Layout.fillWidth: true; Layout.minimumWidth: 0
        spacing: 6
        Marquee { Layout.leftMargin: 8; Layout.fillWidth: true; Layout.minimumWidth: 0; implicitWidth: 0; alwaysScroll: true
            text: t.rel_menu === "Dropdown" ? "Click a song for options" : "Click: queue • Double-click: play • Right-click: next • Hold: menu"; pt: 8.5; fg: t.muted }
        Chip { visible: core.related.length > 0; label: "Queue 5"; tip: "Add the top 5 suggestions to the queue."; onClicked: core.queueRelated(5) }
        Chip { label: "Refresh"; tip: "Load fresh suggestions."; onClicked: { view.replies = 0; core.act("related", 1) } }
    }
    Txt { visible: core.related.length === 0; Layout.leftMargin: 8; pt: 9; color: t.muted
        text: view.replies > 1 ? "No related songs found yet." : "Finding similar songs…" }
    List {
        Layout.fillHeight: true; Layout.fillWidth: true; Layout.minimumWidth: 0; Layout.rightMargin: -view.pad; gutter: view.pad; model: core.related; muted: win.covered
        delegate: Song { id: rel; d: modelData; blocked: win.covered; doubles: t.rel_menu !== "Dropdown"
            function options() { var p = rel.mapToItem(null, rel.width / 2, rel.height)
                menu.show([["Play now", "queue", index], ["Play next", "playnext", index], ["Add to queue", "enqueue", index]].concat(menu.about(modelData.title, modelData.artist)), p.x, p.y) }
            onClicked: doubles ? core.act("enqueue", index) : options()
            onTwice: core.act("queue", index)
            onAsk: doubles ? core.act("playnext", index) : options()
            onHeld: options() }
    }
}
