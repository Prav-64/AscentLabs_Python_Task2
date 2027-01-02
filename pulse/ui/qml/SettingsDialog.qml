import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: prefsBox
    focus: true
    objectName: "prefsBox"
    onClosed: { win.peek = false; if (shortcutsLoader.item) shortcutsLoader.item.capture.action = ""; findField.text = ""; prefsBox.flashKey = ""; win.find = ""; win.contentItem.forceActiveFocus() }
    property int cat: 0
    property string flashKey: ""
    onCatChanged: { sheet.contentY = 0; if (shortcutsLoader.item) shortcutsLoader.item.capture.action = "" }
    Timer { id: flashOff; interval: 2200; onTriggered: prefsBox.flashKey = "" }
    readonly property bool searching: win.find.length > 0
    readonly property var catalog: [
        {cat: 0, key: "theme_mode", title: "Theme mode", tip: "Dynamic, Expressive, AMOLED, Midnight, Soft, or Mono palette.", tags: "dark black oled midnight soft slate charcoal greyscale grayscale color colour dynamic expressive amoled mono appearance theme"},
        {cat: 0, key: "accent", title: "Accent colour", tip: "Pick a custom hex colour or follow the cover art.", tags: "color colour hex picker swatch accent cover art theme"},
        {cat: 0, key: "vividness", title: "Colour strength", tip: "How strongly cover colours tint the app.", tags: "color colour vividness saturation tint intensity strength"},
        {cat: 0, key: "surface", title: "Surface", tip: "Solid, Frosted or Glass panel transparency.", tags: "solid frosted glass translucent transparent opacity panels blur"},
        {cat: 0, key: "thumb", title: "Thumbnail", tip: "Show, blur or hide the album cover art.", tags: "cover art album blur hide show image picture thumbnail"},
        {cat: 0, key: "coverbg", title: "Cover backdrop", tip: "Soft cover art behind the app.", tags: "background wallpaper cover blur behind app backdrop"},
        {cat: 0, key: "blur", title: "Backdrop blur", tip: "How soft the cover backdrop looks.", tags: "background blur softness backdrop"},
        {cat: 0, key: "font_family", title: "Font family", tip: "Choose the interface typeface.", tags: "font typeface family text segoe arial typography"},
        {cat: 0, key: "font_scale", title: "Text scale", tip: "Size of all text (S, M, L, XL).", tags: "font size text scale big small zoom typography"},
        {cat: 0, key: "btn_size", title: "Button size", tip: "Size of the player buttons (S, M, L).", tags: "buttons controls size player small large"},
        {cat: 0, key: "density", title: "List density", tip: "Compact or Cosy spacing for song rows.", tags: "compact cosy cozy rows spacing songs list density"},
        {cat: 0, key: "radius", title: "Corner curvature", tip: "How rounded cards and buttons are.", tags: "round rounded corners radius curvature shape"},
        {cat: 0, key: "icon", title: "App icon", tip: "Note, Disc or Pulse window and taskbar icon.", tags: "app icon note disc pulse wave taskbar window"},
        {cat: 0, key: "icon_path", title: "Custom icon", tip: "Use your own image file as the app icon.", tags: "custom icon image picture png file taskbar"},
        {cat: 1, key: "panel_order", title: "Panel order", tip: "Drag to rearrange Sidebar, Player and Song list.", tags: "panel order sidebar player list drag swap arrange columns layout"},
        {cat: 1, key: "side_panel", title: "Side panel", tip: "Playlists, Related, Lyrics or Off on wide windows.", tags: "sidebar side panel playlists related lyrics off layout"},
        {cat: 1, key: "side_share", title: "Sidebar width", tip: "Width of the side panel on wide windows.", tags: "sidebar width resize column panel layout"},
        {cat: 1, key: "player_share", title: "Player width", tip: "Split between the player and song list.", tags: "player width split resize list layout"},
        {cat: 1, key: "start_panel", title: "Startup dashboard", tip: "Show last song and playlists when opening.", tags: "home startup dashboard start panel open"},
        {cat: 1, key: "tool_labels", title: "Toolbar labels", tip: "Auto, Always, Below icons or No labels.", tags: "toolbar labels icons buttons names controls"},
        {cat: 1, key: "scroll_btns", title: "Jump buttons", tip: "Top and bottom scroll buttons fade out when idle.", tags: "scroll jump top bottom buttons arrows hide layout"},
        {cat: 1, key: "layout_btn", title: "Layout button", tip: "Control whether the layout button cycles panes, window modes, or both.", tags: "layout button window mode compact mini wide smart cycle toggle"},
        {cat: 1, key: "rel_menu", title: "Song actions", tip: "Quick actions or click-to-open menu on Search and Related.", tags: "song actions clicks gesture related search songs quick menu click double right hold long press dropdown queue controls"},
        {cat: 1, key: "pill_open", title: "Open sliders on", tip: "Open volume and speed sliders on hover or click.", tags: "hover click speed volume slider pill popup open controls"},
        {cat: 3, key: "lyric_src", title: "Lyrics source", tip: "Auto, YouTube, LRCLIB, Captions or lyrics.ovh.", tags: "lyrics source youtube lrclib captions ovh provider audio"},
        {cat: 3, key: "lyric_follow", title: "Follow lyrics", tip: "Highlights the current line as the song plays. Turning this off also stops auto-scroll and lyric sync.", tags: "lyrics follow highlight scroll sync timed off on audio"},
        {cat: 3, key: "lyric_autoscroll", title: "Auto-scroll", tip: "Brings the current line back into view once you stop scrolling.", tags: "lyrics auto scroll autoscroll follow browse manual audio"},
        {cat: 1, key: "anim", title: "Motion speed", tip: "Off, Fast, Normal or Relaxed UI animation speed.", tags: "motion animation speed off fast normal relaxed transitions"},
        {cat: 1, key: "cover_anim", title: "Cover transition", tip: "Parallax, Mask, Transform, Fade, or Off.", tags: "cover transition animation parallax mask transform fade off song change"},
        {cat: 1, key: "live_view", title: "Preview while dragging", tip: "Fades Settings out while you drag a slider so you can see the change underneath.", tags: "live view preview drag slider fade instant"},
        {cat: 2, key: "gpu", title: "Graphics", tip: "Choose a GPU adapter (Auto shows which GPU is used) or No acceleration (CPU).", tags: "graphics gpu cpu software acceleration no acceleration render adapter d3d11 performance"},
        {cat: 2, key: "viz_on", title: "Show visualizer", tip: "Audio-reactive shapes over the cover art.", tags: "visualizer visualiser spectrum audio bars show toggle"},
        {cat: 2, key: "viz_style", title: "Style", tip: "Bars, Dots, Mirror or Ribbon visualizer.", tags: "visualizer visualiser style bars dots mirror ribbon wave"},
        {cat: 2, key: "viz_count", title: "Detail", tip: "Number of visualizer shapes or wave points (16–64).", tags: "visualizer detail count bars resolution 16 32 48 64 points"},
        {cat: 2, key: "viz_area", title: "Area", tip: "Use Full cover or Bottom half for the visualizer.", tags: "visualizer area full bottom height"},
        {cat: 2, key: "viz_gap", title: "Spacing", tip: "Gap between shapes or Ribbon wave smoothing.", tags: "visualizer spacing gap tight normal wide smooth wave"},
        {cat: 2, key: "viz_width", title: "Width", tip: "How much of the cover width the visualizer spans.", tags: "visualizer width span size"},
        {cat: 2, key: "viz_gain", title: "Height", tip: "How tall the visualizer shapes can grow.", tags: "visualizer height gain amplitude tall"},
        {cat: 2, key: "viz_flow", title: "Response", tip: "Calm, Balanced or Punchy reaction speed.", tags: "visualizer response calm balanced punchy fluid snappy instant react"},
        {cat: 2, key: "viz_overlap", title: "Overlap", tip: t.viz_style === "Bars" ? "Strong beats can drop down over the title and artist." : "Bars only — switch Style to Bars to enable overlap.", tags: "visualizer overlap bars dip title artist below cover"},
        {cat: 2, key: "viz_alpha", title: "Opacity", tip: "Transparency of the visualizer over the cover.", tags: "visualizer opacity alpha transparency"},
        {cat: 2, key: "aura", title: "Show aura", tip: "Music-reactive cover colour light around the player.", tags: "aura light glow ambient halo show toggle"},
        {cat: 2, key: "aura_mode", title: "Mode", tip: "Cover, Glow or Ambient aura lighting.", tags: "aura mode cover glow ambient edge light breathing"},
        {cat: 2, key: "aura_gain", title: "Intensity", tip: "Brightness and reach of the aura light.", tags: "aura intensity brightness gain reach"},
        {cat: 2, key: "aura_smooth", title: "Smoothness", tip: "Off, Low, Med or High aura smoothing.", tags: "aura smoothness smooth react off low med high"},
        {cat: 2, key: "fx_quality", title: "Effects quality", tip: "High (display Hz), Medium (half Hz), Low (30 FPS, full bar detail), or Off (disables Visualizer, Aura, and UI animations).", tags: "effects quality high medium low off fps hz refresh rate balanced blur fade scroll gpu cpu animations motion performance"},
        {cat: 2, key: "bg_pause", title: "Pause effects in background", tip: "Stop animations while minimised or covered.", tags: "pause background minimize minimise hidden game cpu gpu battery performance"},
        {cat: 3, key: "output", title: "Output", tip: "Select speakers, headphones or audio device.", tags: "audio output device speaker headphones sound dac"},
        {cat: 3, key: "volume", title: "Volume", tip: "Adjust playback loudness.", tags: "audio volume loudness sound mute"},
        {cat: 3, key: "speed", title: "Speed", tip: "Pitch-preserving playback speed (0.5x to 2.0x).", tags: "audio speed tempo rate slower faster pitch rubberband"},
        {cat: 3, key: "block_explicit", title: "Block E songs", tip: "Skip explicit tracks and dim them in your lists.", tags: "explicit block e songs filter clean skip dim"},
        {cat: 3, key: "vol_guard", title: "Volume cap (80%)", tip: "Keep volume capped at 80%.", tags: "volume protection cap limit 80 safe ears speakers"},
        {cat: 3, key: "eq", title: "Equalizer", tip: "5–10 band EQ with Flat, Bass Boost, Warm, Vocal, Acoustic, Electronic, Rock, and Bright presets.", tags: "eq equalizer equaliser bands bass boost warm vocal acoustic electronic rock bright preset frequency db"},
        {cat: 4, key: "cache_usage", title: "Memory & disk usage", tip: "App memory, free memory, free disk space, network rate and playback details.", tags: "cache memory ram free disk space network stats playback details codec stream"},
        {cat: 4, key: "precache_on", title: "Precaching", tip: "Download upcoming songs early for instant starts.", tags: "cache precache preload download next songs buffer"},
        {cat: 4, key: "cache_mode", title: "Caching mode", tip: "Data Saver, Aggressive or Custom ahead count (1–50 songs).", tags: "cache mode data saver aggressive custom ahead songs"},
        {cat: 4, key: "cache_disk", title: "Save cache to disk", tip: "Keep cached songs across restarts or RAM only.", tags: "cache disk save offline persist ram memory"},
        {cat: 4, key: "cache_limit", title: "Memory / disk limit", tip: "Preset or custom RAM (64 MB–16 GB) and disk (64 MB–1 TB or unlimited) caps.", tags: "cache limit size cap custom ram mb gb tb 128 256 512 1024 2048 4096 no limit"},
        {cat: 4, key: "cache_dir", title: "Cache location", tip: "Choose the folder where PulseCache is stored.", tags: "cache location folder directory path move pulsecache"},
        {cat: 4, key: "clear_on_exit", title: "Clear cache on exit", tip: "Delete cached songs whenever the app closes.", tags: "cache clear exit close delete fresh"},
        {cat: 4, key: "clear_cache", title: "Clear cache", tip: "Delete every cached song and cover now.", tags: "cache clear delete wipe songs covers storage"},
        {cat: 5, key: "signin", title: "YouTube sign-in", tip: "Sign in or out for age-restricted songs.", tags: "account youtube sign in out login browser cookies age restricted"},
        {cat: 5, key: "reset", title: "Restore all & Reset everything", tip: "Restore defaults or erase playlists, lyrics, cache and sign-in.", tags: "reset restore defaults factory erase wipe start over account"},
        {cat: 6, key: "shortcuts", title: "Shortcuts", tip: "Click any key binding to rebind it for GUI and terminal.", tags: "shortcuts keyboard keys hotkeys keybinds bindings restore"}
    ]
    readonly property var matches: {
        var q = win.find
        if (!q) return []
        var tokens = q.split(/\s+/).filter(Boolean)
        var all = catalog.slice()
        var rows = core.keyRows || []
        for (var r = 0; r < rows.length; r++) {
            all.push({cat: 6, key: "key:" + rows[r].id, title: rows[r].label, tip: rows[r].keys ? "Shortcut: " + rows[r].keys : "Shortcut: Not set", tags: "shortcut key hotkey keybind " + (rows[r].keys || "") + " " + rows[r].id})
        }
        var out = []
        for (var i = 0; i < all.length; i++) {
            var it = all[i]
            var hay = (it.title + " " + it.tip + " " + it.tags).toLowerCase()
            var ok = true
            for (var k = 0; k < tokens.length; k++) {
                if (hay.indexOf(tokens[k]) < 0) { ok = false; break }
            }
            if (ok) {
                var pageName = pages[it.cat] || ""
                var rank = it.title.toLowerCase().indexOf(q) === 0 ? 0 : it.title.toLowerCase().indexOf(q) >= 0 ? 1 : 2
                out.push({cat: it.cat, page: pageName, key: it.key, title: it.title, tip: it.tip, rank: rank})
            }
        }
        out.sort((a, b) => a.rank - b.rank || a.cat - b.cat)
        return out
    }
    function jumpTo(item) {
        if (!item) return
        prefsBox.cat = item.cat
        prefsBox.flashKey = (item.key === "viz_overlap" && win.t.viz_style !== "Bars") ? "viz_style" : (item.key || "")
        flashOff.restart()
        findField.text = ""
        sheet.contentY = 0
    }
    modal: true; parent: Overlay.overlay
    x: Math.round((parent.width - width) / 2)
    y: slim ? win.bar + 2 : win.bar + Math.max(8, Math.round((parent.height - win.bar - height) / 2))
    width: slim ? Math.max(200, win.width - 8) : Math.min(1060, win.width - 20)
    height: slim ? Math.max(160, win.height - win.bar - 6) : Math.max(160, Math.min(720, win.height - win.bar - 20))
    padding: 0; clip: true
    readonly property bool slim: win.width < 640 || win.height < 460
    readonly property var pages: ["Appearance", "Layout & Controls", "Effects & Graphics", "Audio", "Cache", "Account", "Shortcuts"]
    readonly property var shortPages: ["Style", "Layout", "Effects", "Audio", "Cache", "Account", "Keys"]
    Overlay.modal: Rectangle { color: win.peek ? "#00000000" : "#a0000000"; Behavior on color { ColorAnimation { duration: 160 } } }
    background: Rectangle { opacity: win.peek ? 0 : 1; Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.InOutQuad } }
        radius: (slim ? 16 : 22) * win.round; color: t.card; border.width: 1; border.color: Qt.alpha(t.text, 0.1) }
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 150 * win.an } NumberAnimation { property: "scale"; from: 0.95; to: 1; duration: 180 * win.an; easing.type: Easing.OutCubic } }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 110 * win.an } }
    contentItem: GridLayout {
        opacity: win.peek ? 0 : 1; Behavior on opacity { NumberAnimation { duration: 220; easing.type: Easing.InOutQuad } }
        columns: prefsBox.slim ? 1 : 2; columnSpacing: 0; rowSpacing: 0
        // desktop sidebar (hidden cleanly on small/short windows)
        Rectangle {
            visible: !prefsBox.slim
            Layout.preferredWidth: 204; Layout.fillHeight: true
            color: Qt.alpha(t.bg, 0.45); radius: 22 * win.round
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 6
                Txt { text: "Settings"; pt: 14; font.bold: true; Layout.bottomMargin: 6; Layout.leftMargin: 8 }
                RowLayout {
                    Layout.fillWidth: true; spacing: 4
                    Field {
                        id: findField
                        Layout.fillWidth: true; Layout.minimumWidth: 0
                        placeholderText: "Find a setting"
                        onVisibleChanged: if (!visible && !prefsBox.slim) text = ""
                        onTextChanged: { win.find = text.trim().toLowerCase(); sheet.contentY = 0 }
                        onAccepted: if (prefsBox.matches.length > 0) prefsBox.jumpTo(prefsBox.matches[0])
                        Keys.onEscapePressed: e => {
                            if (text.length > 0) { text = ""; e.accepted = true }
                            else e.accepted = false
                        }
                    }
                    Chip {
                        visible: findField.text.length > 0
                        label: "✕"; tip: "Clear search"
                        onClicked: { findField.text = ""; findField.forceActiveFocus() }
                    }
                }
                Repeater { model: prefsBox.pages
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: 34; radius: 12 * win.round
                        color: !prefsBox.searching && prefsBox.cat === index ? t.tonal : navH.containsMouse ? t.field : "transparent"
                        Txt { x: 10; width: parent.width - 16; height: parent.height; text: modelData; verticalAlignment: Text.AlignVCenter; pt: 9.2; font.bold: !prefsBox.searching && prefsBox.cat === index; color: !prefsBox.searching && prefsBox.cat === index ? t.on_tonal : t.muted; elide: Text.ElideRight }
                        Press { id: navH; onClicked: { findField.text = ""; prefsBox.cat = index } }
                    }
                }
                Item { Layout.fillHeight: true }
                Chip { Layout.fillWidth: true; label: "About · v1.0"; tip: "Version, credits and legal notes"; onClicked: aboutBox.open() }
                Chip { Layout.fillWidth: true; label: "Done"; tip: "Close settings"; bg: t.accent; fg: t.on_accent; onClicked: prefsBox.close() }
            }
        }
        // compact single-row cycling toggle bar for narrow/short windows
        Rectangle {
            visible: prefsBox.slim
            Layout.fillWidth: true; Layout.preferredHeight: 46
            color: Qt.alpha(t.bg, 0.45)
            RowLayout {
                anchors.fill: parent; anchors.leftMargin: 10; anchors.rightMargin: 10; spacing: 8
                Chip {
                    label: prefsBox.shortPages[prefsBox.cat]
                    iconD: "M20 12a8 8 0 1 1-2.3-5.6L20 9M20 4v5h-5"; iconAfter: true; iconSz: 12
                    bg: t.tonal; fg: t.on_tonal
                    tip: "Cycle to " + prefsBox.shortPages[(prefsBox.cat + 1) % prefsBox.pages.length]
                    onClicked: { findField.text = ""; prefsBox.cat = (prefsBox.cat + 1) % prefsBox.pages.length; sheet.contentY = 0 }
                }
                Txt {
                    Layout.fillWidth: true; Layout.minimumWidth: 0
                    horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                    text: (prefsBox.cat + 1) + "/" + prefsBox.pages.length
                    pt: 8.4; color: t.muted
                }
                Chip { label: "✕"; bg: t.accent; fg: t.on_accent; onClicked: prefsBox.close() }
            }
            Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
        }
        ColumnLayout {
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0; Layout.minimumHeight: 0; spacing: 0
        Flickable {
            id: sheet
            interactive: !win.peek
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.minimumWidth: 0; Layout.minimumHeight: 0
            clip: true; contentHeight: body.height + 24; boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: Rail { inset: 14 * win.round }
            Nav { view: sheet; inset: 14 * win.round }
            Column {
                id: body; x: prefsBox.slim ? 12 : 24; y: prefsBox.slim ? 10 : 16; width: Math.max(120, parent.width - 2 * x); spacing: prefsBox.searching ? 8 : 14

                Column {
                    visible: prefsBox.searching; width: parent.width; spacing: 8
                    RowLayout { width: parent.width; spacing: 8
                        Txt { Layout.fillWidth: true; pt: 14; font.bold: true
                            text: prefsBox.matches.length === 0 ? "No settings match \"" + win.find + "\""
                                : prefsBox.matches.length + (prefsBox.matches.length === 1 ? " result" : " results") + " for \"" + win.find + "\"" }
                        Chip { label: "Clear"; onClicked: findField.text = "" }
                    }
                    Repeater { model: prefsBox.searching ? prefsBox.matches : []
                        Rectangle {
                            width: body.width; height: resCol.implicitHeight + 18; radius: 12 * win.round
                            color: resH.containsMouse ? t.tonal : t.field
                            border.width: resH.containsMouse ? 1 : 0; border.color: Qt.alpha(t.accent, 0.35)
                            RowLayout { id: resCol; x: 14; y: 9; width: parent.width - 28; spacing: 12
                                Column { Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 2
                                    Txt { width: parent.width; text: modelData.title; pt: 10; font.bold: true; color: resH.containsMouse ? t.on_tonal : t.text; elide: Text.ElideRight }
                                    Txt { width: parent.width; text: modelData.tip; pt: 8.2; color: resH.containsMouse ? t.on_tonal : t.muted; wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight }
                                }
                                Rectangle { radius: 9 * win.round; color: Qt.alpha(t.accent, resH.containsMouse ? 0.25 : 0.14); implicitWidth: pgTxt.implicitWidth + 16; implicitHeight: 24
                                    Txt { id: pgTxt; anchors.centerIn: parent; text: modelData.page; pt: 8; font.bold: true; color: t.accent }
                                }
                            }
                            Press { id: resH; onClicked: prefsBox.jumpTo(modelData) }
                        }
                    }
                }

                // load each tab only when it is opened
                readonly property bool showPage: prefsBox.visible && !prefsBox.searching
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 0; visible: active; source: "ThemePage.qml" }
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 1; visible: active; source: "LayoutPage.qml" }
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 2; visible: active; source: "EffectsPage.qml" }
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 3; visible: active; source: "AudioPage.qml" }
                Loader { id: shortcutsLoader; width: parent.width; active: parent.showPage && prefsBox.cat === 6; visible: active; source: "ShortcutsPage.qml" }
                Loader { id: stoLoader; width: parent.width; active: parent.showPage && prefsBox.cat === 4; visible: active; source: "CachePage.qml" }
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 5; visible: active; source: "AboutLinks.qml" }
                Loader { width: parent.width; active: parent.showPage && prefsBox.cat === 5; visible: active; source: "AccountPage.qml" }
            }
        }
        Item {
            Layout.fillWidth: true; visible: !prefsBox.searching; implicitHeight: actions.height + (prefsBox.slim ? 14 : 20)
            Rectangle { x: 12; width: parent.width - 24; height: 1; color: Qt.alpha(t.text, 0.08) }
            Flow {
                id: actions
                x: prefsBox.slim ? 12 : 24; y: prefsBox.slim ? 7 : 10; width: parent.width - 2 * x; spacing: 8
                Chip {
                    id: restore
                    label: prefsBox.cat === 6 ? "Restore default shortcuts" : prefsBox.cat === 5 ? "Restore all settings" : "Restore this page"
                    tip: prefsBox.cat === 6 ? "Put every shortcut back to default" : prefsBox.cat === 5 ? "Put every setting and shortcut back to default" : "Put every setting on this page back to default"
                    onClicked: {
                        const page = prefsBox.cat
                        if (page === 6 && shortcutsLoader.item) shortcutsLoader.item.capture.action = ""
                        const askText = page === 6 ? "Restore default shortcuts?" : page === 5 ? "Restore every setting and shortcut to default?" : "Restore all settings on this page to their defaults?"
                        win.confirmBox.ask(askText, () => core.restorePage(page))
                    }
                }
                Chip { visible: prefsBox.cat === 4; label: stoLoader.item && stoLoader.item.sure ? "Confirm clear cache" : "Clear cache"; tip: "Delete every cached song and cover"
                    bg: stoLoader.item && stoLoader.item.sure ? "#c42b1c" : t.field; fg: stoLoader.item && stoLoader.item.sure ? "#ffffff" : t.text; onClicked: if (stoLoader.item) stoLoader.item.clearCache() }
                Chip { visible: prefsBox.cat === 4; label: "Stop playback"; tip: "Stop the current song"; onClicked: core.act("stop") }
                Chip { visible: prefsBox.cat === 4; label: "Save & quit"; tip: "Save everything and close the app"; onClicked: core.act("quit") }
            }
        }
        }
    }
}
