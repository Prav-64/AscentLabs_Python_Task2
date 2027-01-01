import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Shapes
import "."

Column { id: eqTab; width: parent.width; spacing: 14; visible: prefsBox.cat === 3
    property var gains: []
    property var labels: []
    property int bandCount: core.eq.length
    readonly property int step: Math.max(1, Math.ceil(30 * win.k / Math.max(1, (width - 58) / bandCount)))
    property string strokeSvg: ""
    property string fillSvg: ""

    function updateCurve() {
        var g = gains, n = g.length, w = eqArea.width, h = eqArea.height
        if (!n || w <= 0 || h <= 0) { strokeSvg = ""; fillSvg = ""; return }
        var pts = []
        for (var i = 0; i < n; i++) {
            pts.push({x: (i + 0.5) * w / n, y: h * (0.5 - g[i] / 24.0)})
        }
        var d = "M " + pts[0].x.toFixed(1) + " " + pts[0].y.toFixed(1)
        for (var j = 0; j < n - 1; j++) {
            var cx = (pts[j].x + pts[j + 1].x) / 2
            var cy = (pts[j].y + pts[j + 1].y) / 2
            d += " Q " + pts[j].x.toFixed(1) + " " + pts[j].y.toFixed(1) + " " + cx.toFixed(1) + " " + cy.toFixed(1)
        }
        d += " L " + pts[n - 1].x.toFixed(1) + " " + pts[n - 1].y.toFixed(1)
        strokeSvg = d
        fillSvg = "M " + pts[0].x.toFixed(1) + " " + (h / 2).toFixed(1) + " L " + d.slice(2) + " L " + pts[n - 1].x.toFixed(1) + " " + (h / 2).toFixed(1) + " Z"
    }

    function syncFromCore() {
        gains = core.eq.slice()
        labels = core.eqLabels.slice()
        for (var i = 0; i < bandRep.count; i++) {
            var it = bandRep.itemAt(i)
            if (it && i < gains.length) it.setVal(gains[i])
        }
        updateCurve()
    }
    Component.onCompleted: syncFromCore()
    onVisibleChanged: if (visible) syncFromCore()
    Connections { target: core; function onEqChanged() { eqTab.syncFromCore() } }

    Txt { visible: !prefsBox.slim; width: parent.width; text: "Audio & Equalizer"; pt: 14; font.bold: true; bottomPadding: 4 }
    Column { width: parent.width; spacing: 12
    RowLayout { width: parent.width; spacing: 10
        Txt { text: "Output"; pt: 10; font.bold: true }
        Drop { id: outBox; Layout.minimumWidth: 0; Layout.fillWidth: true
            onActivated: core.setOutput(currentText)
            function load() { model = core.outputs(); currentIndex = Math.max(0, model.indexOf(t.output || "")) }
            Connections { target: eqTab; function onVisibleChanged() { if (eqTab.visible) outBox.load() } } } }
    Sections {
        rows: true
        RowLayout { height: 32; spacing: 10
            Txt { text: "Volume"; pt: 10; font.bold: true; Layout.preferredWidth: 56; Layout.alignment: Qt.AlignVCenter }
            Bar { id: volBar; Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter
                Binding on value { when: !volBar.pressed; value: s.volume; restoreMode: Binding.RestoreNone }
                onMoved: core.volume(value) }
            Chip { Layout.preferredWidth: 62; Layout.alignment: Qt.AlignVCenter
                label: Math.round(s.volume * 100) + "%"; fg: s.volume <= 0.001 ? t.muted : t.text
                tip: s.volume <= 0.001 ? "Unmute (M)" : "Mute (M)"
                onClicked: core.mute() }
        }
        RowLayout { height: 32; spacing: 10
            Txt { text: "Speed"; pt: 10; font.bold: true; Layout.preferredWidth: 56; Layout.alignment: Qt.AlignVCenter }
            Bar { id: rateBar; Layout.fillWidth: true; Layout.alignment: Qt.AlignVCenter; from: 0.5; to: 2; stepSize: 0.01
                Binding on value { when: !rateBar.pressed && !rateApply.running; value: s.speedVal; restoreMode: Binding.RestoreNone }
                onMoved: rateApply.restart()
                Timer { id: rateApply; interval: 160; onTriggered: core.setSpeed(rateBar.value) } }
            Chip { Layout.preferredWidth: 62; Layout.alignment: Qt.AlignVCenter
                readonly property real v: rateBar.pressed || rateApply.running ? rateBar.value : s.speedVal
                label: v.toFixed(2) + "x"; fg: Math.abs(v - 1) < 0.01 ? t.text : t.accent
                tip: "Step speed by 0.25x, or drag the slider."
                onClicked: { rateApply.stop(); var n = (Math.floor(s.speedVal / 0.25 + 0.01) + 1) * 0.25; core.setSpeed(n > 2 ? 0.5 : n) } }
        }
    }
    Sections {
        rows: true
        Pick { title: "Block E songs"; key: "block_explicit"; tip: "Skip tracks marked explicit (E)."; names: ["On", "Off"]; values: [true, false] }
        Pick { title: "Volume protection (max 80%)"; key: "vol_guard"; tip: "Cap output at 80%."; names: ["On", "Off"] }
    }
    RowLayout { width: parent.width; spacing: 12
        Txt { text: eqTab.bandCount + " bands"; pt: 9.2; font.bold: true; color: t.accent; Layout.preferredWidth: 64 }
        Bar { Layout.fillWidth: true; from: 5; to: 10; stepSize: 1; snapMode: Slider.SnapAlways; value: eqTab.bandCount
            onMoved: if (Math.round(value) !== eqTab.bandCount) core.setEqBands(Math.round(value)) }
        Txt { visible: !prefsBox.slim; text: "Preset"; pt: 9.2; color: t.muted }
        Drop { id: presetBox; property string picked: "Presets"; displayText: picked; Layout.preferredWidth: prefsBox.slim ? 116 : 148; model: core.eqPresets; currentIndex: 0
            onActivated: { picked = currentText; core.applyEqPreset(currentText) } }
        Chip { visible: !prefsBox.slim; label: "Flat"; tip: "Reset all EQ bands to 0 dB."; onClicked: { presetBox.currentIndex = 0; presetBox.picked = "Flat"; core.applyEqPreset("Flat") } } }
    Rectangle { width: parent.width; height: 240; radius: 16; color: Qt.alpha(t.bg, 0.55); border.width: 1; border.color: Qt.alpha(t.text, 0.08)
        Repeater { model: [{y: 34, txt: "+12"}, {y: 114, txt: "0 dB"}, {y: 194, txt: "-12"}]
            Item { x: 12; y: modelData.y; width: parent.width - 24; height: 1
                Rectangle { x: 32; width: parent.width - 32; height: 1; color: modelData.txt === "0 dB" ? Qt.alpha(t.accent, 0.35) : Qt.alpha(t.text, 0.07) }
                Txt { y: -8; text: modelData.txt; pt: 7.2; color: t.dim } } }
        Shape {
            id: eqArea; x: 46; y: 34; width: parent.width - 58; height: 160; preferredRendererType: Shape.CurveRenderer
            onWidthChanged: eqTab.updateCurve()
            ShapePath {
                strokeWidth: 0; strokeColor: "transparent"
                fillGradient: LinearGradient {
                    x1: 0; y1: 0; x2: 0; y2: eqArea.height
                    GradientStop { position: 0.0; color: Qt.alpha(win.t.accent, 0.28) }
                    GradientStop { position: 0.5; color: Qt.alpha(win.t.accent, 0.04) }
                    GradientStop { position: 1.0; color: Qt.alpha(win.t.accent, 0.20) }
                }
                PathSvg { path: eqTab.fillSvg }
            }
            ShapePath {
                strokeWidth: 2; strokeColor: Qt.alpha(win.t.accent, 0.85); fillColor: "transparent"
                capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                PathSvg { path: eqTab.strokeSvg }
            }
        }
        Row { x: 46; y: 14; width: parent.width - 58; height: parent.height - 24
            Repeater { id: bandRep; model: eqTab.bandCount
                Item { width: parent.width / eqTab.bandCount; height: parent.height
                    function setVal(v) { if (!fader.pressed) fader.value = v }
                    Component.onCompleted: if (index < eqTab.gains.length) fader.value = eqTab.gains[index]
                    Txt { anchors.horizontalCenter: parent.horizontalCenter; y: 0; visible: index % eqTab.step === 0 || fader.pressed
                        text: (fader.value > 0 ? "+" : "") + Math.round(fader.value)
                        pt: eqTab.bandCount > 14 ? 6.5 : 7.5
                        color: Math.abs(fader.value) >= 0.5 ? t.accent : t.dim }
                    Slider { id: fader; orientation: Qt.Vertical; anchors.horizontalCenter: parent.horizontalCenter; y: 20; width: Math.min(26, parent.width); height: 160
                        from: -12; to: 12; stepSize: 0.5
                        onMoved: { presetBox.picked = "Custom"; eqTab.gains[index] = value; eqTab.updateCurve() }
                        onPressedChanged: if (!pressed) core.setEq(eqTab.gains)
                        background: Rectangle { anchors.horizontalCenter: parent.horizontalCenter; width: eqTab.bandCount > 14 ? 3 : 4; height: parent.height; radius: 2; color: Qt.alpha(t.text, 0.14)
                            Rectangle { width: parent.width; radius: 2; color: t.accent
                                property real mid: parent.height / 2
                                property real pos: fader.visualPosition * parent.height
                                y: Math.min(mid, pos); height: Math.abs(pos - mid) } }
                        handle: Rectangle { anchors.horizontalCenter: parent.horizontalCenter; y: fader.visualPosition * (fader.height - height)
                            width: eqTab.bandCount > 14 ? 10 : 13; height: width; radius: width / 2; color: fader.pressed ? t.accent_hi : t.accent; border.width: 1.5; border.color: t.card } }
                    Txt { anchors.horizontalCenter: parent.horizontalCenter; anchors.bottom: parent.bottom; visible: index % eqTab.step === 0; text: eqTab.labels[index] || ""; pt: eqTab.bandCount > 14 ? 6.5 : 7.5; color: t.muted } } } } }
    Rectangle { width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Head { text: "Lyrics"; topPadding: 0 }
    Sections {
        rows: true
        Pick {
            readonly property var allNames: core.options.lyricSettingsNames
            readonly property var allVals: core.options.lyricKeys
            readonly property var empty: s.emptySources || []
            readonly property var kept: allVals.map((v, i) => i).filter(i => allVals[i] === "Auto" || allVals[i] === t.lyric_src || empty.indexOf(allVals[i]) < 0)
            title: "Lyrics source"; key: "lyric_src"
            tip: "Auto checks YouTube and LRCLIB first, then captions and lyrics.ovh. Empty sources are skipped."
            cycle: true; names: kept.map(i => allNames[i]); values: kept.map(i => allVals[i])
        }
        Pick { title: "Synced lyric follow"; key: "lyric_follow"; tip: "Highlight the active line along with the song. Turning this off disables auto-scroll and AI sync."; names: ["On", "Off"]; values: [true, false] }
        Pick { visible: !!t.lyric_follow; title: "Auto-scroll lyrics"; key: "lyric_autoscroll"; tip: "Keep the active line centered. Pauses automatically while you scroll manually."; names: ["On", "Off"]; values: [true, false] }
        Txt { visible: !!t.lyric_follow; width: parent.width; wrapMode: Text.Wrap; pt: 8.6; color: t.muted; topPadding: 6; text: "AI lyric sync runs automatically only when a song has untimed lyrics, and resets between songs." }
    }
    }
}
