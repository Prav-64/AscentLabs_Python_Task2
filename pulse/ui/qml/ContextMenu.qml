import QtQuick
import QtQuick.Controls.Basic
import "."

Popup {
    id: menu
    focus: true
    // modal, so a click that closes the menu can't also play the song under it
    modal: true; dim: false
    property var items: []
    function show(list, x0, y0) { items = list; x = Math.max(8, Math.min(x0, win.width - width - 8)); y = Math.max(win.bar + 4, Math.min(y0, win.height - Math.min(list.length * 36 + 12, win.height - 16) - 8)); open() }
    function run(c, a) {
        if (c === "del") core.remove("", a)
        else if (c === "link") core.importLink(a)
        else if (c.indexOf("pl:") === 0) win.listOp(c.slice(3), a)
        else if (c === "artist") artistBox.show(a)
        else if (c === "radio") core.startArtistRadio(String(a).split(", ")[0].replace(/ - Topic/g, "").trim())
        else if (c === "lyrics:auto") { if (t.lyric_src === "Auto") core.refetchLyrics(); else core.setPref("lyric_src", "Auto") }
        else if (c === "lyrics:refetch") core.refetchLyrics()
        else if (c === "lyrics:follow") core.setPref("lyric_follow", !t.lyric_follow)
        else if (c === "lyrics:autoscroll") core.setPref("lyric_autoscroll", !t.lyric_autoscroll)
        else if (c === "lyrics:sync" || c === "lyrics:timing") core.syncLyrics()
        else if (c === "lyrics:paste") core.pasteLyrics()
        else if (c === "lyrics:clearpaste") core.clearPastedLyrics()
        else if (c === "url") Qt.openUrlExternally(a)
        else if (c === "copy") core.copy(a)
        else if (c.indexOf("found:") === 0) core.found(c.slice(6), a)
        else if (c === "paste") { box.forceActiveFocus(); box.paste(); core.search(box.text) }
        else if (c === "clear") { box.text = ""; core.search("") }
        else core.act(c, a)
    }
    function about(title, artist) { return [["Go to artist", "artist", artist], ["Start artist radio", "radio", artist], ["Copy title", "copy", title + " - " + artist]] }
    function playing(item, x0, y0) {
        var p = item.mapToItem(null, x0, y0)
        show([[s.playing ? "Pause" : "Play", "toggle"], ["Next", "next"], ["Previous", "prev"], [s.shuffled ? "Unshuffle queue" : "Shuffle queue", "shuffle"], ["Change repeat", "repeat"]].concat(about(s.title, s.artist)), p.x, p.y)
    }
    width: 220; padding: 6
    background: Rectangle { radius: 19 * win.round; color: win.t.field; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 120 } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 80 } }
    contentItem: Flickable {
        implicitHeight: Math.min(rows.implicitHeight, win.height - 28); contentHeight: rows.implicitHeight; clip: true; boundsBehavior: Flickable.StopAtBounds
        onVisibleChanged: contentY = 0
        ScrollBar.vertical: Rail { topPadding: 2; bottomPadding: 2 }
        Column {
        id: rows; width: parent.width; spacing: 2
        Repeater { model: menu.items
            Rectangle { width: menu.availableWidth; height: 34; radius: 13 * win.round; color: m.containsMouse ? win.t.tonal : "transparent"
                Txt { x: 8; height: parent.height; text: modelData[3] ? "✓" : ""; color: win.t.accent }
                Txt { x: 28; width: parent.width - 36; height: parent.height; text: modelData[0]; pt: 9.5; color: modelData[3] ? win.t.accent : win.t.text }
                Press { id: m; onClicked: { var c = modelData[1], a = modelData[2] || 0; menu.close(); menu.run(c, a) } } } } } }
}
