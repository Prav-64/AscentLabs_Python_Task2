import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Rectangle {
    id: rightPane
    property alias searchField: box
    // these still need the typed text, so a press on them must not count as leaving the search box
    function keepsSearch(at) {
        if (found.visible && hits.contains(hits.mapFromItem(null, at.x, at.y))) return true
        return [tools, addBtn].some(item => item.contains(item.mapFromItem(null, at.x, at.y)))
    }
    function showCurrent() {
        box.focus = false
        queue.highlight(s.index)
        queue.browsing = false
    }
    y: 0; height: parent.height
    width: win.wide ? main.spots.list.w : parent.width
    x: win.wide ? main.spots.list.x : (main.showRight ? 0 : parent.width)
    visible: win.wide || main.showRight || (main.slideAnim && x < parent.width - 1)
    Behavior on x { enabled: (main.slideAnim && !win.wide) || main.arranging; NumberAnimation { duration: 240 * win.an; easing.type: Easing.OutCubic } }
    radius: (22) * win.round; color: win.glassy || t.aura ? Qt.alpha(t.card, 0.56) : t.card
    border.width: win.glassy ? 1 : 0; border.color: Qt.alpha(t.text, 0.09)
    readonly property int pad: win.width < 500 ? 10 : 16
    ColumnLayout {
        anchors.fill: parent; anchors.margins: rightPane.pad; spacing: win.compact ? 6 : 10
        RowLayout {
            visible: !win.wide; spacing: 12
            Layout.leftMargin: 0
            Art { Layout.preferredWidth: 42; Layout.preferredHeight: 42; radius: (8) * win.round; detail: 84; source: s.art; visible: t.thumb !== "Hide"
                soft: t.thumb === "Blur"
                Press { onClicked: win.goPage(0) } }
            ColumnLayout { Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 0
                Marquee { Layout.fillWidth: true; text: s.title; bold: true }
                Marquee { Layout.fillWidth: true; text: s.artist; pt: 8.5; fg: t.muted } }
            IconBtn { sz: 22; d: s.playing ? "M7 6h3.5v12H7zM13.5 6H17v12h-3.5z" : "M8 5L20 12L8 19Z"; onClicked: core.act("toggle") }
            IconBtn { Layout.rightMargin: -10; sz: 22; d: "M16 6h3v12h-3zM5 6l10 6-10 6z"; onClicked: core.act("next") }
        }
        Seg { visible: win.wide; Layout.fillWidth: true; names: win.tabs.map(i => ["Up next", "Lyrics", "Related"][i - 1]); at: win.tabs.indexOf(win.tab); onPicked: i => win.goPage(win.tabs[i])
            tearable: win.canShelf
            onDragPosChanged: if (pulling >= 0) win.dockSide = sideAt(dragPos.x)
            onPullingChanged: {
                win.docking = pulling >= 0 && ["Up next", "Lyrics", "Related"].indexOf(names[pulling]) >= 0
                if (pulling >= 0) win.dockSide = sideAt(dragPos.x)
            }
            onTorn: (i, side) => { const view = ["", "Up next", "Lyrics", "Related"][win.tabs[i]]; if (view) win.openSide(view, side) }
        }
        StackLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0
            currentIndex: win.tab - 1
            ColumnLayout {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0
                spacing: 9
                Rectangle {
                    id: tools; objectName: "tools"
                    property int order: -1
                    property int find: -1
                    Layout.fillWidth: true; implicitHeight: below ? 50 : 38; radius: 14 * win.round
                    readonly property real cell: (width - 6) / (win.shelfLists ? 4 : 5)
                    FontMetrics { id: lm; font.family: t.font; font.pointSize: 8.4 * win.k }
                    // one answer for the whole row, so labels never show on some buttons only
                    readonly property bool fits: cell >= lm.advanceWidth(find >= 0 ? "Short title" : s.shuffled ? "Unshuffle" : "Playlists") + 34
                    readonly property bool bare: t.tool_labels === "No labels"
                    readonly property bool below: t.tool_labels === "Below icons" || (t.tool_labels === "Always" && !fits); color: Qt.alpha(t.field, 0.6)
                    Row {
                        anchors.fill: parent; anchors.margins: 3
                        Repeater {
                            model: [["shuffle", s.shuffled ? "Unshuffle" : "Shuffle", s.shuffled ? "Restore original saved order" : "Shuffle queue (saved playlist unchanged)", "M3 7h3c5 0 7 10 12 10h3M3 17h3c5 0 7-10 12-10h3M18 4l3 3-3 3M18 14l3 3-3 3"],
                                    ["sort", "Sort", "Cycle sort: A–Z, Z–A, shortest, longest", "M7 4v16M3 16l4 4 4-4M13 6h8M13 12h6M13 18h4"],
                                    ["longest", "Find", "Cycle: longest title, shortest title, longest song, shortest song", "M3 12h18M7 8l-4 4 4 4M17 8l4 4-4 4"],
                                    ["lists", "Playlists", "Save and open playlists", "M4 6h16M4 11h16M4 16h10M18 13.5v5l3.5-2.5z"],
                                    ["remove", "Remove", "Remove the typed song, or the current one", "M5 7h14M10 4h4M7 7l1 13h8l1-13"]]
                            Rectangle {
                                readonly property bool lit: modelData[0] === "shuffle" && !!s.shuffled
                                visible: modelData[0] !== "lists" || !win.shelfLists
                                width: parent.width / (win.shelfLists ? 4 : 5); height: parent.height; radius: 11 * win.round
                                color: lit ? t.tonal : tool.containsMouse ? t.field : "transparent"
                                Grid {
                                    anchors.centerIn: parent; spacing: tools.below ? 1 : 6
                                    columns: tools.below ? 1 : 2
                                    horizontalItemAlignment: Grid.AlignHCenter; verticalItemAlignment: Grid.AlignVCenter
                                    Ico { d: modelData[3]; line: true; sz: 17; c: lit ? t.on_tonal : t.text }
                                    Txt { visible: !tools.bare && (tools.below || tools.fits); width: tools.below ? Math.min(implicitWidth, tools.cell - 4) : implicitWidth; fontSizeMode: Text.HorizontalFit; minimumPointSize: 5; text: modelData[0] === "longest" && tools.find >= 0 ? ["Long title", "Short title", "Long song", "Short song"][tools.find] : modelData[1]; pt: 8.4; color: lit ? t.on_tonal : t.muted }
                                }
                                Tip { visible: tool.containsMouse; text: modelData[1] + ": " + modelData[2] }
                                Press {
                                    id: tool
                                    onClicked: {
                                        const what = modelData[0]
                                        if (what !== "lists" && what !== "remove") { queue.flash = -1; queue.browsing = false }
                                        if (what === "shuffle") core.act("shuffle")
                                        else if (what === "sort") { tools.order = (tools.order + 1) % 4; core.act("sort", tools.order) }
                                        else if (what === "lists") win.openLists()
                                        else if (what === "remove") { core.remove(box.text, s.index); box.text = "" }
                                        else { tools.find = (tools.find + 1) % 4; queue.highlight(core.act("longest", tools.find)) }
                                        box.focus = false
                                    }
                                }
                            }
                        }
                    }
                }
                RowLayout {
                    TextField {
                        id: box; objectName: "search"; Layout.fillWidth: true; Layout.minimumWidth: 0; implicitHeight: 36; leftPadding: 34
                         color: t.text; font.family: t.font; font.pointSize: 9.8 * win.k
                        background: Rectangle { radius: (18) * win.round; color: t.field; border.width: box.activeFocus ? 1 : 0; border.color: t.accent
                            Txt { x: 14; height: parent.height; text: "⌕"; color: t.muted; pt: 11 } }
                        onTextEdited: wait.restart()
                        function forget() {
                            if (activeFocus || menu.visible) return
                            wait.stop(); text = ""; core.search("")
                        }
                        onActiveFocusChanged: if (!activeFocus) Qt.callLater(forget)
                        Marquee { x: 34; width: parent.width - 46; anchors.verticalCenter: parent.verticalCenter; visible: !box.text && !box.preeditText
                            text: "Search song or paste any audio link..."; pt: 9.8; fg: t.muted }
                        onVisibleChanged: if (!visible) { wait.stop(); text = ""; focus = false; core.search("") }
                        onAccepted: {
                            wait.stop()
                            if (/^(https?:|www\.|spotify:|list=|(music\.)?youtube\.com\/|youtu\.be\/|open\.spotify\.com\/|soundcloud\.com\/|bandcamp\.com\/)/i.test(text.trim())) { core.add(text); text = ""; focus = false }
                            else if (found.visible && core.results[found.at] && core.results[found.at].q === text) { core.found("play", found.at); text = ""; focus = false }
                            else core.search(text)
                        }
                        Keys.onDownPressed: found.step(1)
                        Keys.onUpPressed: found.step(-1)
                        MouseArea { anchors.fill: parent; acceptedButtons: Qt.RightButton; cursorShape: Qt.IBeamCursor
                            onClicked: m => { var p = mapToItem(null, m.x, m.y); menu.show([["Paste", "paste"], ["Clear", "clear"]], p.x, p.y) } }
                        Keys.onEscapePressed: { if (!found.visible) { text = ""; core.search("") } focus = false }
                        Timer { interval: 6000; running: box.activeFocus && !box.text && !box.preeditText; onTriggered: box.focus = false }
                        Connections { target: win; function onActiveChanged() { if (!win.active) box.focus = false } }
                        Timer { id: wait; interval: 120; onTriggered: core.search(box.text) }
                        Popup {
                            id: found
                            property int at: 0
                            function step(d) { var n = core.results.length; if (n) { at = (at + d + n) % n; hits.positionViewAtIndex(at, ListView.Contain) } }
                            Connections { target: core; function onResultsChanged() { found.at = 0 } }
                            y: box.height + 6; width: box.parent.width; padding: 8; rightPadding: 0; margins: 8
                            visible: box.visible && (box.activeFocus || menu.visible) && core.results.length > 0 && box.text.length > 1
                            height: Math.min(Math.min(core.results.length, 6) * 54 * win.k + 16, Math.max(70, rightPane.height - 170)); closePolicy: Popup.NoAutoClose
                            background: Rectangle { radius: 19 * win.round; color: t.field; border.width: 1; border.color: Qt.alpha(t.text, 0.08) }
                            contentItem: List { id: hits; model: core.results; muted: menu.visible; gutter: 8; corner: false
                                delegate: Song { id: hit; d: modelData; doubles: t.rel_menu !== "Dropdown"
                                    border.width: index === found.at ? 1 : 0; border.color: t.accent
                                    function options() { var p = hit.mapToItem(null, hit.width / 2, hit.height)
                                        menu.show([["Play now", "found:play", index], ["Play next", "found:next", index]].concat(modelData.at === undefined ? [["Add to queue", "found:add", index]] : [], menu.about(modelData.title, modelData.artist)), p.x, p.y) }
                                    onClicked: {
                                        if (!doubles) options()
                                        else if (modelData.at === undefined) core.found("add", index)
                                        else { box.text = ""; box.focus = false; core.found("play", index) }
                                    }
                                    onTwice: { box.text = ""; box.focus = false; core.found("play", index) }
                                    onAsk: doubles ? core.found("next", index) : options()
                                    onHeld: options() } }
                        }
                    }
                    Chip { id: addBtn; objectName: "addBtn"; Layout.minimumWidth: 0; label: "+ Add"; bg: t.accent; fg: t.on_accent; tip: "Add the typed song or link."; onClicked: { core.add(box.text); box.text = ""; box.focus = false } }
                    IconBtn { implicitWidth: 36; implicitHeight: 36; sz: 20; line: true; d: "M3 6h6l2 2h10v11H3z"; tip: "Open local audio files."; onClicked: addAudio.open() }
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 6
                    Txt { Layout.leftMargin: 8; Layout.fillWidth: true; Layout.minimumWidth: 0; elide: Text.ElideRight; text: rightPane.width >= 440 ? s.count : String(s.count).split(" • ")[0]; pt: 8.5; color: t.muted
                        HoverHandler { id: ch_ }
                        Tip { visible: ch_.hovered; text: "Cached songs play without downloading again. A dot marks each one." } }
                    Chip { visible: !!s.radioArtist && !s.radioSaved; label: "Save radio"; bg: t.accent; fg: t.on_accent; tip: "Save this artist radio as a playlist and keep its cache"; onClicked: core.saveArtistRadio() }
                    Chip { visible: !!s.radioArtist; label: "Radio: " + s.radioArtist + "  ✕"; bg: t.tonal; fg: t.on_tonal; tip: s.radioSaved ? "Close artist radio" : "Close radio (unsaved radio songs will be cleared from cache)"
                        onClicked: {
                            if (s.radioSaved) core.stopArtistRadio()
                            else win.confirmBox.ask("Close " + s.radioArtist + " radio? Unsaved cached radio songs will be cleared. Save it as a playlist first to keep them.", () => core.stopArtistRadio())
                        } }
                    Toggle { label: "Autoplay"; tip: "Play the next track when this one ends."; on: s.next; d: "M6 6l10 6-10 6zM19 6v12"; onClicked: core.act("autonext") }
                    Toggle { label: "Queue"; tip: "Add similar tracks when the list ends."; on: s.queue; d: "M7 8a4 4 0 1 0 0 8c4 0 6-8 10-8a4 4 0 1 1 0 8c-4 0-6-8-10-8"; onClicked: core.act("autoqueue") }
                }
                List {
                    id: queue; objectName: "queue"; externalHover: true; Layout.rightMargin: -rightPane.pad; gutter: rightPane.pad; muted: found.visible || win.covered; Layout.fillHeight: true; Layout.fillWidth: true; reuseItems: true; model: core.tracks
                    property bool browsing: false
                    property string track: s.uid
                    property string shown: ""
                    property int playing: s.index
                    property int tapped: -1
                    function follow() {
                        var changed = shown !== track
                        if (!visible || s.index < 0 || s.index >= count) return
                        shown = track
                        var picked = tapped === s.index
                        tapped = -1
                        if (browsing) return
                        glide.stop(); forceLayout()
                        var row = itemAtIndex(s.index)
                        if (changed && picked && row && row.y >= contentY && row.y + row.height <= contentY + height) return
                        var from = contentY
                        positionViewAtIndex(s.index, ListView.Center)
                        var to = contentY
                        if (changed && win.an > 0.01 && Math.abs(to - from) > 1) { contentY = from; glide.from = from; glide.to = to; glide.start() }
                    }
                    NumberAnimation { id: glide; target: queue; property: "contentY"; duration: 420 * win.an; easing.type: Easing.InOutCubic }
                    onUserScrolled: { browsing = true; flash = -1; glide.stop() }
                    onTrackChanged: { browsing = false; flash = -1; Qt.callLater(follow) }
                    onPlayingChanged: Qt.callLater(follow)
                    onCountChanged: { flash = -1; Qt.callLater(follow) }
                    onVisibleChanged: if (visible) Qt.callLater(follow)
                    onHeightChanged: Qt.callLater(follow)
                    Component.onCompleted: Qt.callLater(follow)
                    property int flash: -1
                    function highlight(i) {
                        if (i < 0 || i >= count) return
                        browsing = true
                        flash = i
                        glide.stop(); forceLayout()
                        var from = contentY
                        positionViewAtIndex(i, ListView.Center)
                        var to = contentY
                        if (win.an > 0.01 && Math.abs(to - from) > 1) { contentY = from; glide.from = from; glide.to = to; glide.start() }
                    }
                    property int dragFrom: -1
                    property int dragTo: -1
                    dragging: dragFrom >= 0
                    readonly property real pitch: count > 0 && itemAtIndex(indexAt(8, contentY + 8)) ? itemAtIndex(indexAt(8, contentY + 8)).height : 54
                    delegate: Song { d: model; active: index === s.index; managed: true
                        border.width: index === queue.flash ? 2 : 0; border.color: t.accent
                        readonly property int f: queue.dragFrom
                        readonly property int to: queue.dragTo
                        opacity: f === index ? 0 : fade
                        transform: Translate {
                            y: f < 0 ? 0 : index > f && index <= to ? -height : index < f && index >= to ? height : 0
                            Behavior on y { enabled: f >= 0; NumberAnimation { duration: 120 * win.an; easing.type: Easing.OutCubic } } } }
                    MouseArea {
                        id: drag; parent: queue; z: 3; anchors.fill: parent; anchors.rightMargin: queue.gutter
                        hoverEnabled: true; preventStealing: true; acceptedButtons: Qt.LeftButton | Qt.RightButton
                        cursorShape: queue.dragFrom >= 0 ? Qt.ClosedHandCursor : Qt.PointingHandCursor
                        property int row: -1
                        property real startY: 0
                        function rowAt() { return queue.indexAt(8, mouseY + queue.contentY) }
                        function aim() { if (queue.dragFrom >= 0) queue.dragTo = Math.max(0, Math.min(queue.count - 1, Math.floor((mouseY + queue.contentY - queue.originY) / queue.pitch))) }
                        onPressed: m => { queue.flash = -1; row = rowAt(); startY = m.y }
                        onPositionChanged: m => {
                            queue.mouse = Qt.point(m.x, m.y)
                            if (pressedButtons & Qt.LeftButton && row >= 0 && queue.dragFrom < 0 && Math.abs(m.y - startY) > 8) { queue.userScrolled(); queue.dragFrom = row }
                            aim()
                        }
                        onExited: queue.mouse = Qt.point(-1, -1)
                        onReleased: m => {
                            var a = queue.dragFrom, b = queue.dragTo
                            if (a >= 0) { queue.dragFrom = -1; queue.dragTo = -1; var y = queue.contentY; core.move(a, b); queue.contentY = y }
                            else if (row >= 0 && row === rowAt()) {
                                if (m.button === Qt.RightButton) { var p = mapToItem(null, width / 2, m.y); menu.show([["Play now", "play", row], ["Play next", "soon", row], ["Move up", "up", row], ["Move down", "down", row], ["Remove", "del", row]].concat(menu.about(queue.itemAtIndex(row).d.title, queue.itemAtIndex(row).d.artist)), p.x, p.y) }
                                else { queue.tapped = row; queue.browsing = false; core.act("play", row) }
                            }
                            row = -1
                        }
                        onCanceled: { queue.dragFrom = -1; queue.dragTo = -1; row = -1 }
                        Timer { interval: 16; repeat: true; running: queue.dragFrom >= 0 && (drag.mouseY < 40 || drag.mouseY > drag.height - 40)
                            onTriggered: {
                                var top = queue.originY, end = top + Math.max(0, queue.contentHeight - queue.height)
                                queue.contentY = Math.max(top, Math.min(end, queue.contentY + (drag.mouseY < 40 ? -9 : 9))); drag.aim() } }
                    }
                    Rectangle {
                        parent: queue; z: 4; visible: queue.dragFrom >= 0
                        width: queue.width - queue.gutter; height: queue.pitch; radius: (13) * win.round
                        y: Math.max(0, Math.min(queue.height - height, drag.mouseY - height / 2))
                        color: win.t.tonal; opacity: 0.96
                        property var item: queue.dragFrom >= 0 ? queue.itemAtIndex(queue.dragFrom) : null
                        property var song: null
                        onItemChanged: if (item) song = { title: item.d.title, artist: item.d.artist }
                        Column { anchors.verticalCenter: parent.verticalCenter; x: 16; width: parent.width - 32
                            Marquee { width: parent.width; text: parent.parent.song ? parent.parent.song.title : ""; bold: true }
                            Marquee { width: parent.width; text: parent.parent.song ? parent.parent.song.artist : ""; pt: 9; fg: win.t.muted } }
                    }
                }
            }
            Loader { active: win.sidePage !== 2; sourceComponent: lyricsComp }
            Loader { active: win.sidePage !== 3; sourceComponent: relatedComp }
        }
    }
    Component { id: lyricsComp; LyricsView { pad: rightPane.pad } }
    Component { id: relatedComp; RelatedView { pad: rightPane.pad } }
}
