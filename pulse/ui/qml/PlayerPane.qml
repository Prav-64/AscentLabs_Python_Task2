import QtQuick
import QtQuick.Layouts
import "."

Item {
    id: leftPane
    y: 0; height: parent.height
    width: win.wide ? Math.min(main.spots.player.w, win.unit * 42) : parent.width
    x: win.wide ? main.spots.player.x + (main.spots.player.w - width) / 2 : (main.showLeft ? 0 : -parent.width)
    visible: win.wide || main.showLeft || (main.slideAnim && x > -parent.width + 1)
    Behavior on x { enabled: (main.slideAnim && !win.wide) || main.arranging; NumberAnimation { duration: 240 * win.an; easing.type: Easing.OutCubic } }

    readonly property real u: win.snap(Math.max(0.8, Math.min(1.5, (win.side ? width * 0.52 : width) / 420, win.mini ? 1 : win.height / 640)))
        * (t.btn_size === "S" ? 0.85 : t.btn_size === "L" ? 1.18 : 1)
    readonly property real tu: Math.min(u, ((win.side ? width * 0.52 : width) - 2 * win.edge) / 300)
    Rectangle {
        visible: win.mini; anchors.fill: parent; anchors.margins: 8; radius: 18 * win.round
        color: Qt.alpha(t.card, 0.78); border.width: 1; border.color: Qt.alpha(t.text, 0.08)
    }
    ColumnLayout {
        anchors.fill: parent; anchors.margins: win.mini ? 12 : 0; spacing: win.mini ? 4 : win.compact ? 2 : 8
        Item { visible: win.mini; Layout.fillHeight: true }
        Item {
            id: topRow
            z: 1; Layout.fillWidth: true; Layout.maximumWidth: win.mini ? Number.POSITIVE_INFINITY : 720; Layout.alignment: Qt.AlignHCenter
            Layout.leftMargin: win.mini ? 8 : win.edge; Layout.rightMargin: win.mini ? 8 : win.edge
            implicitHeight: win.mini ? 60 : 44 * leftPane.u
            readonly property real iconW: 44 * leftPane.u
            readonly property real menuW: 36 * leftPane.u
            readonly property real rightW: (refreshBtn.visible ? iconW : 0) + menuW
            readonly property real availW: win.mini
                ? width - 56 - 12 - 8 - rightW - (iconW + 18) - 64
                : width - (iconW + rightW) - 12 - (rate_text.implicitWidth + 34)
            readonly property real sliderW: Math.max(0, Math.min(win.mini ? 140 : 168 * leftPane.u, availW))
            TapHandler { enabled: win.mini && !win.covered; acceptedButtons: Qt.RightButton; onTapped: point => menu.playing(parent, point.position.x, point.position.y) }
            Rectangle {
                id: sp
                objectName: "speedPill"; anchors.left: parent.left
                onOpenChanged: if (open) vp.open = false
                visible: !win.mini
                property bool open: false
                readonly property bool click: t.pill_open === "Click"
                property bool want: !click && (sh.hovered || sb.pressed)
                onClickChanged: open = false
                Timer { interval: 2500; running: sp.click && sp.open && !sh.hovered && !sb.pressed; onTriggered: sp.open = false }
                function step() { var n = (Math.floor(s.speedVal / 0.25 + 0.01) + 1) * 0.25; core.setSpeed(n > 2 ? 0.5 : n) }
                onWantChanged: if (want) { spShut.stop(); open = true } else spShut.restart()
                Timer { id: spShut; interval: 350; onTriggered: sp.open = false }
                readonly property real pad: open ? 12 : 0
                anchors.leftMargin: 0
                implicitHeight: 44 * leftPane.u; width: open ? rate_text.implicitWidth + 34 + topRow.sliderW : rate_text.implicitWidth; height: implicitHeight
                radius: 22 * win.round; color: open ? t.field : "transparent"; clip: true
                Behavior on width { NumberAnimation { duration: 200 * win.an; easing.type: Easing.OutCubic } }
                HoverHandler { id: sh }
                WheelHandler { onWheel: event => core.setSpeed(s.speedVal + (event.angleDelta.y > 0 ? 0.01 : -0.01)) }
                Txt { id: rate_text; x: sp.pad; width: implicitWidth; height: parent.height; font.bold: true; pt: 9.5
                    readonly property real v: sb.pressed || spApply.running ? sb.value : s.speedVal
                    text: v.toFixed(2) + "x"; color: Math.abs(v - 1) < 0.01 ? t.muted : t.accent
                    Press { id: rate; onClicked: if (sp.click) sp.open = !sp.open; else sp.step() }
                }
                Bar { id: sb; x: sp.pad + rate_text.implicitWidth + 10; width: topRow.sliderW; anchors.verticalCenter: parent.verticalCenter
                    from: 0.5; to: 2.0; stepSize: 0.01; opacity: sp.open ? 1 : 0; visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                    Binding on value { when: !sb.pressed && !spApply.running; value: s.speedVal; restoreMode: Binding.RestoreNone }
                    onMoved: spApply.restart()
                    Timer { id: spApply; interval: 160; onTriggered: core.setSpeed(sb.value) } }
            }
            Art { id: miniArt; visible: win.mini; anchors.left: parent.left; anchors.verticalCenter: parent.verticalCenter
                width: visible ? 56 : 0; height: width; radius: 12 * win.round; detail: 112; source: s.art || "" }
            Column {
                visible: win.mini && width > 24; clip: true; anchors.left: miniArt.right; anchors.leftMargin: 12; anchors.right: vp.left; anchors.rightMargin: 8; spacing: 2; anchors.verticalCenter: parent.verticalCenter
                Marquee { width: parent.width; text: s.title; pt: 12; bold: true }
                Marquee { width: parent.width; text: s.artist; pt: 9; fg: t.muted }
            }
            Rectangle {
                id: vp
                anchors.right: refreshBtn.left; height: implicitHeight
                onOpenChanged: if (open) sp.open = false
                property bool open: false
                readonly property bool click: t.pill_open === "Click"
                property bool want: !click && (vh.hovered || vb.pressed)
                onClickChanged: open = false
                Timer { interval: 2500; running: vp.click && vp.open && !vh.hovered && !vb.pressed; onTriggered: vp.open = false }
                onWantChanged: if (want) { shut.stop(); open = true } else shut.restart()
                Timer { id: shut; interval: 350; onTriggered: vp.open = false }
                implicitHeight: 44 * leftPane.u; width: open ? topRow.iconW + 18 + topRow.sliderW : topRow.iconW; radius: (22) * win.round; color: open ? t.field : "transparent"; clip: true
                Behavior on width { NumberAnimation { duration: 200 * win.an; easing.type: Easing.OutCubic } }
                HoverHandler { id: vh }
                WheelHandler { onWheel: event => core.volume(Math.max(0, Math.min(1, s.volume + event.angleDelta.y / 2400))) }
                Bar { id: vb; anchors.right: parent.right; anchors.rightMargin: topRow.iconW + 4; width: topRow.sliderW; anchors.verticalCenter: parent.verticalCenter; opacity: vp.open ? 1 : 0; visible: opacity > 0
                    Behavior on opacity { NumberAnimation { duration: 140 } }
                    Binding on value { when: !vb.pressed; value: s.volume; restoreMode: Binding.RestoreNone }
                    onMoved: core.volume(value) }
                IconBtn { anchors.right: parent.right; sz: 22 * leftPane.u; implicitWidth: topRow.iconW; implicitHeight: implicitWidth; d: s.volume > 0 ? "M3 9h4l5-4v14l-5-4H3zM15 8.5l1-1q4 4.5 0 9l-1-1q3-3.5 0-7z" : "M3 9h4l5-4v14l-5-4H3zM15 9l6 6-1 1-6-6z"; onClicked: if (vp.click && !vp.open) vp.open = true; else core.mute() }
            }
            IconBtn { id: refreshBtn; anchors.right: menuBtn.left; visible: !win.mini || win.width >= 380; width: visible ? implicitWidth : 0; d: "M20 12a8 8 0 1 1-2.3-5.6M20 3v5h-5"; line: true; sz: 18 * leftPane.u; implicitWidth: topRow.iconW; implicitHeight: implicitWidth; tip: "Reload audio if playback stalls."; onClicked: { sp.open = false; vp.open = false; core.resetAll() } }
            IconBtn { id: menuBtn; anchors.right: parent.right; anchors.rightMargin: 0; d: "M4 8h10M18 8h2M4 16h2M10 16h10M16 6a2 2 0 1 0 .01 0M8 14a2 2 0 1 0 .01 0"; line: true; sz: 21 * leftPane.u; implicitWidth: topRow.menuW; implicitHeight: topRow.iconW; tip: "Settings (O)"; onClicked: prefsBox.open() }
        }
        GridLayout {
        id: deck; columns: win.side ? 2 : 1; columnSpacing: 0; rowSpacing: win.compact ? 2 : 8
        Layout.fillWidth: true; Layout.fillHeight: !win.mini; Layout.alignment: Qt.AlignHCenter
        Item {
            visible: !win.mini
            z: 1
            Layout.fillWidth: !win.side; Layout.fillHeight: true
            Layout.preferredWidth: win.side ? deck.width * 0.48 : -1
            Item {
                id: coverStage
                Binding { target: win; property: "coverItem"; value: coverStage }
                anchors.centerIn: parent
                width: Math.max(0, Math.min(parent.width - 2 * win.edge, parent.height - 8, 640)); height: width
                visible: !win.mini && width >= 72
                scale: tap.pressed ? 0.96 : s.playing ? 1.0 : 0.93
                Behavior on scale { NumberAnimation { duration: 340 * win.an; easing.type: Easing.OutQuint } }

                property real pauseDim: s.playing ? 0.0 : 0.14
                Behavior on pauseDim { NumberAnimation { duration: 260 * win.an; easing.type: Easing.OutCubic } }

                property string artA: ""
                property string artB: ""
                property bool useA: true
                property bool awaitingSwap: false
                property int lastIdx: -1
                property string lastTitle: ""
                property real dir: 1
                property real progress: 1.0

                function launchSwap() {
                    if (!awaitingSwap) return
                    awaitingSwap = false
                    waitReady.stop()
                    useA = !useA
                    if (win.an <= 0.01 || t.cover_anim === "Off") {
                        swapAnim.stop()
                        progress = 1.0
                    } else {
                        swapAnim.restart()
                    }
                }

                function triggerSwap(newArt, idx, title) {
                    if (!lastTitle) {
                        artA = newArt; useA = true; progress = 1.0
                        lastIdx = idx; lastTitle = title
                        return
                    }
                    if (title === lastTitle) {
                        if (useA) artA = newArt; else artB = newArt
                        return
                    }
                    dir = (lastIdx >= 0 && idx < lastIdx) ? -1 : 1
                    lastIdx = idx; lastTitle = title
                    if (useA) artB = newArt; else artA = newArt
                    awaitingSwap = true
                    var targetSlot = useA ? slotB : slotA
                    if (targetSlot.ready || !newArt) {
                        launchSwap()
                    } else {
                        waitReady.restart()
                    }
                }

                Timer { id: waitReady; interval: 80; onTriggered: coverStage.launchSwap() }
                Connections { target: core
                    function onChanged() { coverStage.triggerSwap(s.art, s.index, s.uid) } }
                Component.onCompleted: triggerSwap(s.art, s.index, s.uid)

                NumberAnimation {
                    id: swapAnim
                    target: coverStage; property: "progress"
                    from: 0.0; to: 1.0
                    duration: Math.max(1, 360 * win.an)
                    easing.type: t.anim_ease === "Bouncy" ? Easing.OutBack
                               : t.anim_ease === "Smooth" ? Easing.OutCubic
                               : t.anim_ease === "Linear" ? Easing.Linear
                               : Easing.OutQuint
                    easing.overshoot: 1.05
                }

                Item {
                    anchors.fill: parent; visible: t.thumb !== "Hide"
                                                CoverSlot {
                        id: slotA
                        src: coverStage.artA; incoming: coverStage.useA; p: coverStage.progress
                        dir: coverStage.dir; mode: t.cover_anim || "Parallax"; useOverlay: !!t.anim_overlay
                        pauseDim: coverStage.pauseDim
                        onReadyChanged: if (ready && coverStage.awaitingSwap && !coverStage.useA) coverStage.launchSwap()
                    }
                    CoverSlot {
                        id: slotB
                        src: coverStage.artB; incoming: !coverStage.useA; p: coverStage.progress
                        dir: coverStage.dir; mode: t.cover_anim || "Parallax"; useOverlay: !!t.anim_overlay
                        pauseDim: coverStage.pauseDim
                        onReadyChanged: if (ready && coverStage.awaitingSwap && coverStage.useA) coverStage.launchSwap()
                    }
                }

                Rectangle {
                    id: playPulse; z: 4
                    anchors.centerIn: parent; width: Math.min(68, coverStage.width * 0.6); height: width; radius: (width / 2) * win.round
                    color: Qt.alpha(t.bg, 0.72); border.width: 1; border.color: Qt.alpha(t.accent, 0.35)
                    opacity: 0; scale: 0.8; visible: opacity > 0.01
                    Ico { anchors.centerIn: parent; sz: 28; c: t.accent; d: s.playing ? "M7 6h3.5v12H7zM13.5 6H17v12h-3.5z" : "M8 5L20 12L8 19Z" }
                    SequentialAnimation {
                        id: pulseAnim
                        ParallelAnimation {
                            NumberAnimation { target: playPulse; property: "opacity"; from: 0; to: 0.95; duration: 90 * win.an; easing.type: Easing.OutQuad }
                            NumberAnimation { target: playPulse; property: "scale"; from: 0.78; to: 1.05; duration: 130 * win.an; easing.type: Easing.OutCubic }
                        }
                        ParallelAnimation {
                            NumberAnimation { target: playPulse; property: "opacity"; from: 0.95; to: 0; duration: 240 * win.an; easing.type: Easing.InOutQuad }
                            NumberAnimation { target: playPulse; property: "scale"; from: 1.05; to: 1.22; duration: 240 * win.an; easing.type: Easing.OutCubic }
                        }
                    }
                    Connections { target: core; property bool wasPlay: false; property bool init: false
                        function onChanged() {
                            if (!init) { wasPlay = s.playing; init = true; return }
                            if (wasPlay !== s.playing) {
                                wasPlay = s.playing
                                if (win.an > 0.01 && t.anim_pulse) pulseAnim.restart()
                            }
                        } }
                }

                // fixed gradient under the visualizer, fading in and out smoothly with it
                Rectangle {
                    z: 4; anchors.fill: parent; radius: t.radius
                    opacity: t.thumb !== "Hide" ? Math.min(1, bars.shown * bars.motion * win.live) * (0.35 + 0.65 * t.viz_alpha) : 0
                    visible: opacity > 0.004
                    gradient: Gradient {
                        GradientStop { position: 0.45; color: "#00000000" }
                        GradientStop { position: 1.0; color: "#99000000" }
                    }
                }

                Viz { id: bars; z: 5; stage: coverStage }
                TapHandler { id: tap; enabled: !win.covered; onTapped: if (!win.overToast) core.act("toggle") }
                TapHandler { enabled: !win.covered; acceptedButtons: Qt.RightButton; onTapped: point => menu.playing(coverStage, point.position.x, point.position.y) }
            }
        }
        ColumnLayout {
            Layout.leftMargin: win.mini ? 8 : win.edge; Layout.rightMargin: win.mini ? 8 : win.edge; Layout.bottomMargin: win.compact ? 0 : 16; spacing: win.compact ? 2 : 6
            Layout.maximumWidth: win.mini ? Number.POSITIVE_INFINITY : 720; Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
            Layout.fillWidth: true; Layout.fillHeight: false
            Marquee { visible: !win.mini; Layout.fillWidth: true; text: s.title; pt: win.compact ? 14 : 17; bold: true }
            RowLayout {
                visible: !win.mini; Layout.fillWidth: true; Layout.bottomMargin: win.compact ? 2 : 14; spacing: 7
                EBadge { visible: !!s.explicit }
                Marquee { Layout.fillWidth: true; text: s.artist; pt: 11; fg: who.containsMouse ? t.accent : t.muted
                    Press { id: who; onClicked: if (s.artist && s.artist !== "Buffering...") artistBox.show(s.artist) } }
                IconBtn { implicitWidth: 34; implicitHeight: 34; sz: 22; line: !s.fav; c: s.fav ? t.accent : t.muted; tip: s.fav ? "Remove from Favourites" : "Add to Favourites"
                    d: "M12 20S4 15 4 9.500A4.500 4.500 0 0 1 12 7a4.500 4.500 0 0 1 8 2.500C20 15 12 20 12 20z"; onClicked: core.toggleFavourite() }
            }
            Bar {
                id: seek; Layout.fillWidth: true; buf: p.buf; busy: s.buffering && p.buf < 1
                property real stamp: 0
                property int lastGen: -1
                property bool hold: false
                Timer { id: seekHold; interval: 280; onTriggered: seek.hold = false }
                onPressedChanged: if (!pressed) { hold = true; seekHold.restart(); core.seek(value) }
                Connections { target: core
                    function onTicked() {
                        seek.stamp = Date.now()
                        if (seek.pressed || seek.hold) return
                        var target = s.dur > 0 ? seek.snap(Math.max(0, Math.min(1, p.pos / s.dur))) : 0
                        if (s.gen !== seek.lastGen) {
                            seek.lastGen = s.gen
                            seek.value = target
                            return
                        }
                        if (!s.advancing || target >= seek.value || (seek.value - target) * s.dur > 0.25) {
                            seek.value = target
                        }
                    } }
                property real owed: 0
                // move in whole pixels, so the window isn't redrawn for changes nobody can see
                function snap(v) { var px = Math.max(1, width * Screen.devicePixelRatio); return Math.round(v * px) / px }
                Connections {
                    target: win
                    enabled: s.advancing && !seek.pressed && !seek.hold && s.dur > 0
                    function onTick(step) {
                        seek.owed += step
                        if (seek.owed < 0.095) return
                        seek.owed = 0
                        var dt = Math.min(0.3, (Date.now() - seek.stamp) / 1000)
                        var est = (p.pos + dt * parseFloat(s.speed)) / s.dur
                        seek.value = Math.min(1, Math.max(seek.value, seek.snap(est)))
                    }
                }
            }
            RowLayout { Txt { text: p.at; pt: 9; color: t.muted }
                Item { Layout.fillWidth: true } Txt { text: s.end; pt: 9; color: t.muted } }
            RowLayout {
                Layout.topMargin: win.compact ? 0 : 14; Layout.bottomMargin: win.compact ? 0 : 6; spacing: 0
                Layout.leftMargin: 0; Layout.rightMargin: 0
                Layout.fillWidth: true; Layout.maximumWidth: Number.POSITIVE_INFINITY; Layout.alignment: Qt.AlignHCenter
                IconBtn {
                    id: layoutBtn
                    objectName: "layoutBtn"
                    visible: true
                    implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu
                    sz: 19 * leftPane.tu; line: true
                    readonly property string mode: t.layout_btn || "Smart"
                    readonly property string winState: win.mini ? "Mini" : win.wide ? "Wide" : "Compact"
                    readonly property var steps: {
                        var winSteps = [
                            { name: "Wide", kind: "win", winMode: "Wide" },
                            { name: "Compact", kind: "win", winMode: "Compact" },
                            { name: "Mini", kind: "win", winMode: "Mini" },
                        ]
                        var paneSteps = win.canShelf
                            ? [
                                { name: "Standard", kind: "pane", side: "Off", order: "side,player,list" },
                                { name: "Flipped", kind: "pane", side: "Off", order: "side,list,player" },
                                { name: "Playlists", kind: "pane", side: "Playlists", order: "side,player,list" },
                                { name: "Up next", kind: "pane", side: "Up next", order: "side,player,list" },
                                { name: "Lyrics", kind: "pane", side: "Lyrics", order: "side,player,list" },
                                { name: "Related", kind: "pane", side: "Related", order: "side,player,list" },
                              ]
                            : [
                                { name: "Standard", kind: "pane", side: "Off", order: "side,player,list" },
                                { name: "Flipped", kind: "pane", side: "Off", order: "side,list,player" },
                              ]
                        if (mode === "Window modes") return winSteps
                        if (mode === "Layouts") return win.wide ? paneSteps : winSteps
                        if (win.mini) return [{ name: "Mini", kind: "win", winMode: "Mini" }, { name: "Wide", kind: "win", winMode: "Wide" }]
                        if (!win.wide) return [{ name: "Compact", kind: "win", winMode: "Compact" }, { name: "Mini", kind: "win", winMode: "Mini" }, { name: "Wide", kind: "win", winMode: "Wide" }]
                        return paneSteps.concat([
                            { name: "Compact", kind: "win", winMode: "Compact" },
                            { name: "Mini", kind: "win", winMode: "Mini" },
                        ])
                    }
                    readonly property int at: {
                        if (mode === "Window modes" || !win.wide) {
                            for (var j = 0; j < steps.length; j++)
                                if (steps[j].kind === "win" && steps[j].winMode === winState) return j
                            return 0
                        }
                        var cur = win.canShelf ? t.side_panel : "Off"
                        var flipped = win.order.indexOf("list") < win.order.indexOf("player")
                        for (var i = 0; i < steps.length; i++) {
                            if (steps[i].kind !== "pane") continue
                            var pf = steps[i].order.indexOf("list") < steps[i].order.indexOf("player")
                            if (steps[i].side === cur && pf === flipped) return i
                        }
                        return 0
                    }
                    d: win.canShelf && win.wide && t.side_panel !== "Off"
                        ? "M3 5h18v14H3zM9 5v14M15 5v14"
                        : "M3 5h18v14H3zM12 5v14"
                    c: (win.canShelf && win.wide && t.side_panel !== "Off") || !win.wide ? t.accent : t.muted
                    tip: (steps[(at + 1) % steps.length].kind === "win" ? "Window: " : "Layout: ")
                        + steps[at].name + " → " + steps[(at + 1) % steps.length].name
                    onClicked: {
                        sp.open = false; vp.open = false
                        var nxt = steps[(at + 1) % steps.length]
                        if (nxt.kind === "win") {
                            win.setWindowMode(nxt.winMode)
                            if (nxt.winMode === "Wide") {
                                win.arrange("side,player,list")
                                core.setPref("side_panel", "Off")
                            }
                        } else {
                            win.arrange(nxt.order)
                            core.setPref("side_panel", nxt.side)
                        }
                    }
                }
                Item { Layout.fillWidth: true }
                IconBtn { d: "M4 8h3l8 8h4M4 16h3l8-8h4M17 5.5l3 2.5-3 2.5M17 13.5l3 2.5-3 2.5"; line: true; sz: 22 * leftPane.tu; implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu; c: s.shuffled ? t.accent : t.text; tip: s.shuffled ? "Unshuffle (restore saved order)" : "Shuffle queue (saved playlist unchanged)"; onClicked: core.act("shuffle") }
                Item { Layout.fillWidth: true }
                IconBtn { sz: 24 * leftPane.tu; implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu; d: "M5 6h3v12H5zM19 6v12l-10-6z"; tip: "Previous song"; onClicked: core.act("prev") }
                Item { Layout.fillWidth: true }
                IconBtn { implicitWidth: (win.compact ? 50 : 58) * leftPane.tu; implicitHeight: implicitWidth; color: hot ? Qt.lighter(t.accent, 1.15) : t.accent; c: t.on_accent; sz: 28 * leftPane.tu
                    radius: (s.playing ? width / 2 : 18) * win.round
                    Behavior on radius { NumberAnimation { duration: 220 * win.an; easing.type: Easing.OutCubic } }
                    d: s.playing ? "M7 6h3.5v12H7zM13.5 6H17v12h-3.5z" : "M8 5L20 12L8 19Z"; onClicked: core.act("toggle")
                    Ico { anchors.centerIn: parent; sz: parent.width + 14; line: true; c: t.accent; d: "M12 1.5A10.5 10.5 0 0 1 22.5 12"; visible: s.buffering
                        RotationAnimation on rotation { running: s.buffering && !win.quiet; from: 0; to: 360; duration: 750; loops: Animation.Infinite } } }
                Item { Layout.fillWidth: true }
                IconBtn { sz: 24 * leftPane.tu; implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu; d: "M16 6h3v12h-3zM5 6l10 6-10 6z"; tip: "Next song"; onClicked: core.act("next") }
                Item { Layout.fillWidth: true }
                IconBtn { d: "M5 11V8h13M15 5l3 3-3 3M19 13v3H6M9 13l-3 3 3 3" + (s.repeat === "one" ? "M12 11v2" : ""); line: true; sz: 22 * leftPane.tu; implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu
                    c: s.repeat === "off" ? t.text : t.accent; tip: "Repeat: off, all or one"; onClicked: core.act("repeat") }
                Item { Layout.fillWidth: true }
                IconBtn {
                    id: addToPlBtn
                    objectName: "addToPlBtn"
                    implicitWidth: 36 * leftPane.tu; implicitHeight: 44 * leftPane.tu
                    sz: 21 * leftPane.tu; line: true
                    d: "M3 6h12M3 11h12M3 16h8M17 13v6M14 16h6"
                    c: t.muted
                    tip: "Save current song to a playlist"
                    onClicked: saveToPlBox.open()
                }
            }
        }
        }
        Item { visible: win.mini; Layout.fillHeight: true }
    }
}
