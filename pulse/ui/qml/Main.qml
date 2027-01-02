import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Dialogs
import "."

ApplicationWindow {
    id: win
    visible: true; title: "Pulse Player"
    width: Math.min(1040, Screen.desktopAvailableWidth - 24); height: Math.min(800, Screen.desktopAvailableHeight - 48)
    minimumWidth: Math.min(300, Screen.desktopAvailableWidth); minimumHeight: Math.min(240, Screen.desktopAvailableHeight - 48)
    readonly property bool mini: height < 400
    readonly property real unit: metrics.height
    FontMetrics { id: metrics; font.family: win.t.font; font.pointSize: 10 * win.t.k }
    readonly property bool side: !wide && !mini && width >= 560 && width > height * 1.05
    onSideChanged: refade()
    onMiniChanged: refade()
    readonly property bool compact: height < 700
    readonly property int edge: width < 500 ? 12 : 28
    property string find: ""
    property bool capturing: false
    property bool peek: false
    readonly property bool nogpu: renderMode !== "GPU"
    readonly property bool bgHidden: visibility === Window.Minimized || visibility === Window.Hidden
    property bool bgQuiet: false
    readonly property bool bgWantQuiet: !!t.bg_pause && !active && s.seen === false
    onBgWantQuietChanged: if (bgWantQuiet) quietDelay.restart(); else { quietDelay.stop(); bgQuiet = false }
    Timer { id: quietDelay; interval: 900; onTriggered: if (win.bgWantQuiet) win.bgQuiet = true }
    readonly property bool quiet: bgHidden || bgQuiet
    signal tick(real dt)
    // Fade smoothly on both background exit and return so Alt+Tab never pops abruptly.
    property real live: quiet ? 0 : 1
    Behavior on live { enabled: !win.bgHidden; NumberAnimation { duration: 420 * win.an; easing.type: Easing.InOutCubic } }
    onActiveChanged: if (active) { quietDelay.stop(); bgQuiet = false; core.wake() }
    onVisibilityChanged: core.wake()
    property bool playing: !!s.playing
    onPlayingChanged: settle.restart()
    Timer { id: settle; interval: 2500 }
    // one clock for everything that moves. a running animation makes Qt redraw on every screen refresh,
    // so a capped rate comes from a plain timer and FrameAnimation is only used for "Display"
    readonly property bool moving: (win.playing || settle.running) && (!win.quiet || (win.live > 0.01 && !win.bgHidden))
    readonly property bool highFx: t.fx_quality === "High"
    readonly property bool medFx: t.fx_quality === "Medium"
    readonly property bool lowFx: t.fx_quality === "Low"
    readonly property bool fxOff: t.fx_quality === "Off"
    readonly property int halfHz: Math.max(30, Math.round((core.refreshHz || 60) / 2))
    // High = display refresh rate, Medium = half display rate, Low = 30 FPS, Off = all effects & UI animations off
    readonly property int rate: fxOff ? 0 : highFx ? 0 : medFx ? halfHz : 30
    Binding { target: core; property: "clock"; value: win.moving && !win.fxOff ? win.rate : 0 }
    Connections { target: core
        function onFrame(dt) { win.tick(dt) } }
    FrameAnimation {
        running: win.moving && !win.rate && !win.fxOff
        onTriggered: win.tick(Math.min(frameTime, 0.1))
    }
    property int navHeight: wide || mini ? 0 : 46
    property var t: core.theme
    property var s: core.st
    property var p: core.pb
    property real k: t.k * snap(Math.max(0.94, Math.min(1, width / 460, height / 640)))
    // new text and icon sizes are costly to draw, so a drag moves through a few of them
    function snap(v) { return sizing ? Math.round(v * 20) / 20 : v }
    property bool wide: width >= unit * 50 && !mini
    readonly property bool canShelf: wide && width >= unit * 60
    property int page: 0
    property string logo: ""
    property int tab: win.page > 0 && win.page !== win.sidePage ? win.page : (win.tabs[0] || 1)
    property string song: s.uid
    onSongChanged: if (tab === 3 || sidePage === 3) Qt.callLater(loadRelated)
    onTabChanged: if (tab === 3 && sidePage !== 3) Qt.callLater(loadRelated)
    function loadRelated() { core.act("related") }
    Item { visible: false; Repeater { model: core.related
        Item { Image { source: modelData.art || modelData.thumb || ""; sourceSize: Qt.size(84, 84); asynchronous: true } } } }
    onWideChanged: { main.slideAnim = false; slideOff.stop(); refade() }
    onCompactChanged: refade()
    // no fade while the edge is being dragged, or the layout stays washed out until the drag ends
    property bool sizing: false
    readonly property Item box: rightPane.searchField
    function showCurrent() { rightPane.showCurrent() }
    // the panes only glide for a reorder, never while the window is being resized
    function arrange(order) {
        main.arranging = true
        arranged.restart()
        core.setPref("panel_order", order)
    }
    function setWindowMode(mode) {
        if (win.visibility === Window.Maximized || win.visibility === Window.FullScreen)
            win.showNormal()
        var aw = Screen.desktopAvailableWidth, ah = Screen.desktopAvailableHeight
        var w = mode === "Mini" ? 380 : mode === "Compact" ? 460 : 1040
        var h = mode === "Mini" ? 260 : mode === "Compact" ? 740 : 800
        win.width = Math.max(win.minimumWidth, Math.min(w, aw - 24))
        win.height = Math.max(win.minimumHeight, Math.min(h, ah - 48))
        refade()
    }
    function refade() { if (!sizing) resizeFade.restart() }
    function goPage(p) {
        if (p < 0 || p > 3) return
        if (win.mini && p !== 0) return
        // Never open a duplicate Lyrics or Related view when it is already visible in the sidebar
        if (win.wide && win.sidePage === p) {
            win.page = 1
            return
        }
        if (win.wide && p === 0) return
        if (!win.wide && p !== win.page) { main.slideAnim = true; slideOff.restart() }
        win.page = p
    }
    property int bar: ownBar ? 40 : 0
    property bool glassy: t.surface !== "Solid"
    property real an: fxOff ? 0 : t.anim
    property Item coverItem: null
    readonly property var fxHues: s.palette ? s.palette : [t.accent, t.accent, t.accent, t.accent]
    property bool overToast: false
    property var confirmBox: null
    // the queue reads the pointer position itself, so it has to be told when something is on top of it
    readonly property bool covered: prefsBox.visible || aboutBox.visible || artistBox.visible || keyHelp.visible || plBox.visible || saveToPlBox.visible || startBox.visible || nameBox.visible || sure.visible || menu.visible
    // the live values while an edge is being dragged, saved on release
    property bool docking: false
    property string dockSide: "left"
    property real dragSide: -1
    property real dragPlayer: -1
    readonly property int shelf: canShelf && t.side_panel !== "Off" ? Math.round(Math.max(unit * 14, width * (dragSide >= 0 ? dragSide : t.side_share))) : 0
    function openSide(view, side) {
        var rest = win.order.filter(n => n !== "side")
        var next = (side === "right") ? rest.concat(["side"]) : ["side"].concat(rest)
        arrange(next.join(","))
        core.setPref("side_panel", view)
    }
    readonly property bool shelfLists: shelf > 0 && t.side_panel === "Playlists"
    onShelfListsChanged: if (shelfLists) plBox.close()
    function openLists() { if (!shelfLists) plBox.open() }
    readonly property var order: {
        var o = String(t.panel_order).split(",")
        return o.length === 3 && ["side", "player", "list"].every(n => o.indexOf(n) >= 0) ? o : ["side", "player", "list"]
    }
    // a view shown in the side panel is not offered again as a tab
    readonly property int sidePage: !shelf ? 0 : t.side_panel === "Up next" ? 1 : t.side_panel === "Lyrics" ? 2 : t.side_panel === "Related" ? 3 : 0
    readonly property var tabs: [1, 2, 3].filter(i => i !== sidePage)
    onSidePageChanged: { if (sidePage && tab === sidePage) page = tabs[0] || 1; if (sidePage === 3) Qt.callLater(loadRelated) }
    function listOp(op, name) {
        if (op === "open") {
            if (s.radioArtist && !s.radioSaved)
                sure.ask("Open '" + name + "'? Unsaved " + s.radioArtist + " radio songs will be cleared from cache.", () => core.playlistOp("open", name))
            else
                core.playlistOp("open", name)
        }
        else if (op === "rename") nameBox.ask(name)
        else if (op === "duplicate") core.duplicateList(name)
        else if (op === "share") core.shareList(name)
        else if (op === "export") { saveList.listName = name; saveList.open() }
        else if (op === "titles" || op === "m3u") { saveText.listName = name; saveText.kind = op; saveText.open() }
        else if (op === "files" || op === "mp3") { saveFolder.listName = name; saveFolder.kind = op; saveFolder.open() }
        else if (op === "add") addAudio.open()
        else if (op === "formats") Qt.callLater(menu.show, [["Song titles", "pl:titles", name], ["Song links", "pl:share", name], ["M3U playlist", "pl:m3u", name],
            ["My audio files", "pl:files", name], ["My files as MP3", "pl:mp3", name], ["Pulse Player file", "pl:export", name]], menu.x, menu.y)
        else if (op === "delete") sure.ask("Delete the playlist '" + name + "'?", () => core.playlistOp("delete", name))
    }
    readonly property real round: Math.min(2.5, t.radius / 18)
    color: t.bg
    Behavior on color { ColorAnimation { duration: 350 } }

    Image { width: 1; height: 1; opacity: 0.001; source: s.nextArt || ""; sourceSize: Qt.size(640, 640); asynchronous: true; cache: true }
    Image { width: 1; height: 1; opacity: 0.001; source: s.prevArt || ""; sourceSize: Qt.size(640, 640); asynchronous: true; cache: true }

    // backdrop + aura fuse into one low-res opaque layer with native-res dither on output
    Backdrop {}

    readonly property bool typing: !!activeFocusItem && activeFocusItem.cursorPosition !== undefined
    function leaveField(at) {
        var f = activeFocusItem
        if (typing && !rightPane.keepsSearch(at) && !f.contains(f.mapFromItem(null, at.x, at.y))) f.focus = false
    }
    function skip(sec) { if (s.dur > 0) core.seek(Math.max(0, Math.min(1, (p.pos + sec) / s.dur))) }
    function jump(tenth) { if (s.dur > 0) core.seek(tenth / 10) }
    function stepSpeed(by) {
        core.setSpeed(s.speedVal + by * 0.05)
    }
    Hotkeys {}
    ArtistDialog { id: artistBox }
    KeyHelpDialog { id: keyHelp }

    Item {
        id: main
        anchors.fill: parent; anchors.margins: win.width < 500 || win.mini ? 8 : 16; anchors.topMargin: win.bar + (win.wide ? tools.strip : 4)
        anchors.bottomMargin: anchors.margins + win.navHeight; clip: true
        property bool showLeft: win.wide || win.mini || win.page === 0
        property bool showRight: !win.mini && (win.wide || win.page > 0)
        property bool slideAnim: false
        property bool arranging: false
        Timer { id: arranged; interval: 340 * win.an + 40; onTriggered: main.arranging = false }
        readonly property var spots: {
            var least = win.unit * 17
            var rawSide = win.shelf > 0 ? win.shelf - 12 : 0
            var sideW = rawSide > 0 ? Math.max(win.unit * 12, Math.min(rawSide, width - least * 2 - 24)) : 0
            var room = width - 12 - (sideW > 0 ? sideW + 12 : 0), at = 0, out = {}
            var player = room * (win.dragPlayer >= 0 ? win.dragPlayer : t.player_share)
            player = room >= least * 2 ? Math.max(least, Math.min(room - least, player)) : room / 2
            for (const name of win.order) {
                var w = name === "side" ? sideW : name === "player" ? player : room - player
                out[name] = { x: at, w: w }
                if (w > 0) at += w + 12
            }
            return out
        }
        Timer { id: slideOff; interval: 280; onTriggered: main.slideAnim = false }

        Loader {
            active: win.shelf > 0; x: main.spots.side.x; width: main.spots.side.w; height: parent.height
            Behavior on x { enabled: main.arranging; NumberAnimation { duration: 320 * win.an; easing.type: Easing.InOutCubic } }
            sourceComponent: SidePanel {}
        }

        PlayerPane { id: leftPane }

        QueuePane { id: rightPane }

    }
    PanelTools { id: tools; anchors.fill: main; anchors.topMargin: -strip; z: 20; visible: win.wide; spots: main.spots }

    ParallelAnimation {
        id: resizeFade
        NumberAnimation { target: main; property: "opacity"; from: 0.15; to: 1; duration: 220 * win.an; easing.type: Easing.OutCubic }
        NumberAnimation { target: main; property: "scale"; from: 0.975; to: 1; duration: 260 * win.an; easing.type: Easing.OutCubic }
    }

    Seg {
        visible: !win.wide && !win.mini; names: ["Player", "Up next", "Lyrics", "Related"]; at: win.page; onPicked: i => win.goPage(i)
        anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; anchors.bottomMargin: 8
        width: Math.min(720, main.width - 2 * win.edge)
    }
    // Show both left and right sidebar drop zones while dragging any tab out
    Repeater {
        model: ["left", "right"]
        Rectangle {
            readonly property bool active: win.dockSide === modelData
            readonly property real zoneW: win.shelf > 0 ? main.spots.side.w : Math.max(win.unit * 14, win.width * t.side_share)
            visible: opacity > 0; opacity: win.docking ? (active ? 1 : 0.42) : 0; z: 50
            Behavior on opacity { NumberAnimation { duration: 140 * win.an } }
            width: zoneW
            x: modelData === "left" ? main.anchors.margins : win.width - zoneW - main.anchors.margins
            y: main.y; height: main.height; radius: 22 * win.round
            color: Qt.alpha(t.accent, active ? 0.18 : 0.06)
            border.width: active ? 2 : 1; border.color: Qt.alpha(t.accent, active ? 1 : 0.5)
            Txt {
                anchors.centerIn: parent
                text: active ? (modelData === "left" ? "Drop on left" : "Drop on right") : (modelData === "left" ? "Left side" : "Right side")
                font.bold: active; color: active ? t.accent : t.muted
            }
        }
    }
    Toast { id: toast }
    Item {
        anchors.fill: parent; z: 100
        PointHandler { acceptedButtons: Qt.AllButtons; onActiveChanged: if (active) win.leaveField(point.scenePosition) }
    }
    TitleBar {}

    ConfirmDialog { id: sure }
    ContextMenu { id: menu }
    PlaylistDialog { id: plBox }
    SaveToPlaylistDialog { id: saveToPlBox }
    NameDialog { id: nameBox }
    FileDialog { id: saveText; property string listName; property string kind; fileMode: FileDialog.SaveFile; defaultSuffix: kind === "m3u" ? "m3u8" : "txt"; nameFilters: [kind === "m3u" ? "M3U playlist (*.m3u8)" : "Text (*.txt)"]; onAccepted: core.exportAs(listName, kind, selectedFile) }
    FolderDialog { id: saveFolder; property string listName; property string kind; onAccepted: core.exportAs(listName, kind, selectedFolder) }
    FileDialog { id: addAudio; fileMode: FileDialog.OpenFiles; nameFilters: ["Audio (*.mp3 *.m4a *.aac *.flac *.wav *.ogg *.opus *.wma)"]; onAccepted: core.openFiles(selectedFiles) }
    FileDialog { id: pickList; nameFilters: ["Playlists (*.json *.m3u *.m3u8 *.txt)"]; onAccepted: core.importFile(selectedFile) }
    DropArea { anchors.fill: parent; onDropped: drop => { if (drop.hasUrls) core.addFiles(drop.urls) } }
    FileDialog { id: saveList; property string listName; fileMode: FileDialog.SaveFile; defaultSuffix: "json"; nameFilters: ["Playlist (*.json)"]; onAccepted: core.exportList(listName, selectedFile) }
    QtObject {
        id: startBox
        property bool want: false
        readonly property bool visible: want && !!startLoader.item && startLoader.item.visible
        function open() { want = true; if (startLoader.item) startLoader.item.open() }
        function close() { if (startLoader.item) startLoader.item.close(); want = false }
    }
    Loader {
        id: startLoader; active: startBox.want || !!t.start_panel; source: "StartDialog.qml"
        onLoaded: {
            item.closed.connect(() => { startBox.want = false })
            if (startBox.want) item.open()
        }
    }
    Component.onCompleted: if (t.start_panel) Qt.callLater(startBox.open)
    AboutDialog { id: aboutBox }
    FolderDialog { id: pickCache; onAccepted: core.setPref("cache_dir", selectedFolder) }
    FileDialog { id: pickIcon; nameFilters: ["Images (*.png *.ico *.jpg *.svg)"]; onAccepted: core.setPref("icon_path", selectedFile.toString()) }

    SettingsDialog { id: prefsBox }
}
