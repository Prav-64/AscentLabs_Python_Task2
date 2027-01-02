import QtQuick
import QtQuick.Effects
import Pulse 1.0
import "."

Item {
    id: backdrop
    anchors.fill: parent
    readonly property bool hasAura: !win.nogpu && t.fx_quality !== "Off" && auraNode.visible
    readonly property int bgMode: ambientHost.visible ? 1 : win.glassy && !t.coverbg ? 2 : 0
    readonly property int auraStyle: !hasAura ? 0 : auraNode.isGlow ? 1 : auraNode.isAmbient ? 2 : auraNode.around ? 3 : 0
    readonly property real boxW: auraNode.shown ? auraNode.art.width * auraNode.art.scale : 0
    readonly property real boxH: auraNode.shown ? auraNode.art.height * auraNode.art.scale : 0
    readonly property real reach: Math.max(10, boxW * (0.3 + 0.2 * t.aura_gain))
    readonly property real room: auraNode.shown ? Math.max(0, auraNode.centre.y - boxH / 2) : 0
    readonly property real rise: Math.max(10, Math.min(reach, room * 0.95))
    readonly property real tuck: Math.max(boxW + 2 * reach, boxH + 2 * rise) / 64
    readonly property real corner: 18 * win.round * (auraNode.shown ? auraNode.art.scale : 1)
    readonly property real bgSat: t.theme_mode === "Mono" ? -1.0 : t.theme_mode === "Soft" ? -0.35 : t.theme_mode === "Midnight" ? -0.18 : t.theme_mode === "Expressive" ? 0.55 : t.theme_mode === "AMOLED" ? 0.42 : 0.25

    // cached static blurred cover — never re-runs MultiEffect while aura animates
    Item {
        id: ambientHost
        readonly property bool low: t.fx_quality === "Medium" || t.fx_quality === "Low"
        width: low ? 96 : 160; height: low ? 60 : 100; clip: true
        visible: win.glassy && t.coverbg && !win.nogpu
        property string bgA: ""
        property string bgB: ""
        property bool useA: true
        property string cur: s.art
        onCurChanged: {
            if (!cur) return
            if (!bgA && !bgB) { bgA = cur; useA = true; return }
            if (useA && cur !== bgA) { bgB = cur; useA = false }
            else if (!useA && cur !== bgB) { bgA = cur; useA = true }
        }
        Item {
            anchors.centerIn: parent; width: ambientHost.low ? 64 : 128; height: width
            layer.enabled: !win.nogpu; layer.smooth: true
            scale: Math.max(ambientHost.width, ambientHost.height) / (ambientHost.low ? 52 : 102)
            Image { id: wImgA; anchors.fill: parent; source: ambientHost.bgA; sourceSize: Qt.size(ambientHost.low ? 64 : 128, ambientHost.low ? 64 : 128); fillMode: Image.PreserveAspectCrop; asynchronous: true; visible: false }
            Image { id: wImgB; anchors.fill: parent; source: ambientHost.bgB; sourceSize: Qt.size(ambientHost.low ? 64 : 128, ambientHost.low ? 64 : 128); fillMode: Image.PreserveAspectCrop; asynchronous: true; visible: false }
            MultiEffect {
                anchors.fill: parent; source: wImgA; autoPaddingEnabled: false
                blurEnabled: true; blur: t.surface === "Glass" ? t.blur * 0.55 : t.blur; blurMax: ambientHost.low ? 12 : 24; saturation: backdrop.bgSat
                opacity: ambientHost.useA ? (t.surface === "Glass" ? 0.56 : 0.36) : 0
                visible: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: 420 * win.an; easing.type: Easing.InOutQuad } }
            }
            MultiEffect {
                anchors.fill: parent; source: wImgB; autoPaddingEnabled: false
                blurEnabled: true; blur: t.surface === "Glass" ? t.blur * 0.55 : t.blur; blurMax: ambientHost.low ? 12 : 24; saturation: backdrop.bgSat
                opacity: !ambientHost.useA ? (t.surface === "Glass" ? 0.56 : 0.36) : 0
                visible: opacity > 0.01
                Behavior on opacity { NumberAnimation { duration: 420 * win.an; easing.type: Easing.InOutQuad } }
            }
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0.0; color: Qt.alpha(win.t.bg, 0.54) }
                GradientStop { position: 0.5; color: Qt.alpha(win.t.bg, 0.70) }
                GradientStop { position: 1.0; color: Qt.alpha(win.t.bg, 0.86) }
            }
        }
    }
    ShaderEffectSource {
        id: bgSource
        visible: false
        sourceItem: ambientHost
        hideSource: true
        live: ambientHost.visible
        textureSize: Qt.size(ambientHost.low ? 96 : 160, ambientHost.low ? 60 : 100)
    }

    // single opaque zero-FBO pass composites backdrop + aura + native-res IGN dither
    ShaderEffect {
        anchors.fill: parent
        visible: !win.nogpu && (backdrop.bgMode > 0 || backdrop.auraStyle > 0)
        blending: false
        property var bgTex: bgSource
        property color bgCol: win.color
        property color tonalCol: win.t.tonal
        property color c0: auraNode.isGlow ? auraNode.hues[0] : auraNode.mix(auraNode.h0, auraNode.h1, 0)
        property color c1: auraNode.isGlow ? auraNode.hues[1] : auraNode.mix(auraNode.h1, auraNode.h2, 1)
        property color c2: auraNode.isGlow ? auraNode.hues[2] : auraNode.mix(auraNode.h2, auraNode.h3, 2)
        property color c3: auraNode.isGlow ? auraNode.hues[3] : auraNode.mix(auraNode.h3, auraNode.h0, 3)
        property vector4d pos01: auraNode.isAmbient
            ? Qt.vector4d(
                0.12 + 0.07 * Math.sin(auraNode.phase), 0.14 + 0.06 * Math.cos(auraNode.phase * 1.3),
                0.08 + 0.08 * Math.sin(auraNode.phase + 2.1), 0.86 + 0.05 * Math.cos(auraNode.phase * 1.7 + 1.0))
            : Qt.vector4d(
                0.10 + 0.05 * Math.sin(auraNode.phase), 0.08 + 0.05 * Math.cos(auraNode.phase),
                0.05 + 0.05 * Math.sin(auraNode.phase + 1.7), 0.75 + 0.05 * Math.cos(auraNode.phase + 3.4))
        property vector4d pos23: auraNode.isAmbient
            ? Qt.vector4d(
                0.88 + 0.06 * Math.sin(auraNode.phase + 3.4), 0.18 + 0.07 * Math.cos(auraNode.phase * 1.5 + 2.0),
                0.90 + 0.07 * Math.sin(auraNode.phase + 4.9), 0.84 + 0.06 * Math.cos(auraNode.phase * 1.2 + 3.1))
            : Qt.vector4d(
                0.52 + 0.05 * Math.sin(auraNode.phase + 3.1), 0.42 + 0.05 * Math.cos(auraNode.phase + 6.2),
                0.98 + 0.05 * Math.sin(auraNode.phase + 4.6), 0.55 + 0.05 * Math.cos(auraNode.phase + 9.2))
        property vector4d coverRect: Qt.vector4d(auraNode.centre.x, auraNode.centre.y, backdrop.boxW / 2 - backdrop.tuck, backdrop.boxH / 2 - backdrop.tuck)
        property vector4d coverParams: Qt.vector4d(backdrop.reach, backdrop.rise, Math.max(2, backdrop.corner - backdrop.tuck),
            auraNode.shown ? Math.max(24, Math.min(64, auraNode.centre.y - auraNode.art.height / 2)) : 64)
        property vector4d area: Qt.vector4d(width, height, backdrop.auraStyle, backdrop.bgMode)
        property vector4d fx: Qt.vector4d(
            auraNode.isGlow || auraNode.isAmbient ? Math.min(1, auraNode.gain) : Math.min(1, auraNode.gain * 0.9),
            backdrop.auraStyle === 3 ? auraNode.side(0) : auraNode.levels[0],
            auraNode.levels[1],
            backdrop.auraStyle === 3 ? auraNode.side(4) : auraNode.levels[4])
        property vector4d sides: Qt.vector4d(
            auraNode.side(2), auraNode.side(3), auraNode.opacity,
            0.85 + 0.28 * Math.pow(auraNode.levels[0], 1.5))
        fragmentShader: "../backdrop.frag.qsb"
    }

    property int cpuBgVer: 0
    Connections { target: core; enabled: win.nogpu
        function onCoverReady(address) { if (address === s.art) backdrop.cpuBgVer += 1 } }

    Loader {
        anchors.fill: parent
        active: win.nogpu
        sourceComponent: SwBackdrop {
            id: swBg
            readonly property string url: !win.glassy || !t.coverbg || !s.art || backdrop.cpuBgVer < 0 ? "" : core.backdropCover(s.art, t.blur, String(win.t.bg), t.surface, t.theme_mode)
            readonly property real topFade: auraNode.shown ? Math.max(24, Math.min(64, auraNode.centre.y - auraNode.art.height / 2)) : 64
            function syncBg() { swBg.configure(swBg.url, String(win.t.bg), String(win.t.tonal), win.glassy, !!t.coverbg) }
            function syncAura() {
                var active = auraNode.visible && (auraNode.fullScreen || auraNode.around)
                swBg.setAura(t.aura_mode, active, auraNode.hues[0], auraNode.hues[1], auraNode.hues[2], auraNode.hues[3],
                             auraNode.gain, auraNode.opacity, auraNode.phase, auraNode.levels,
                             auraNode.centre.x, auraNode.centre.y, backdrop.boxW, backdrop.boxH, backdrop.reach, backdrop.rise, swBg.topFade, backdrop.corner)
            }
            onWidthChanged: { syncBg(); syncAura() }
            onHeightChanged: { syncBg(); syncAura() }
            onUrlChanged: syncBg()
            Component.onCompleted: { syncBg(); syncAura() }
            Connections { target: core; function onThemeChanged() { swBg.syncBg(); swBg.syncAura() } }
            Connections { target: auraNode; function onStepped() { swBg.syncAura() } function onVisibleChanged() { swBg.syncAura() } function onOpacityChanged() { swBg.syncAura() } }
            Connections { target: win.t; function onValueChanged(key) { if (key === "aura_mode" || key === "aura_gain") swBg.syncAura() } }
        }
    }

    Aura { id: auraNode }
}
