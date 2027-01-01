import QtQuick
import "."

Item {
    id: aura
    anchors.fill: parent
    signal stepped
    property real awake: t.fx_quality !== "Off" && t.aura && s.playing && s.volume > 0 ? 1 : 0
    Behavior on awake { NumberAnimation { duration: 480 * win.an; easing.type: Easing.InOutCubic } }
    opacity: awake * win.live
    visible: awake > 0.004
    readonly property string hueKey: String(s.palette || [t.accent, t.accent, t.accent, t.accent])
    readonly property var hues: hueKey.split(",")
    readonly property real gain: t.aura_gain * Math.pow(Math.max(0, s.volume), 0.2)
    property var levels: [0, 0, 0, 0, 0]
    property var lvlBuf: [[0, 0, 0, 0, 0], [0, 0, 0, 0, 0]]
    property int lvlBack: 0
    property bool lit: false
    property real phase: 0
    property real owed: 0
    function mix(a, b, side) {
        var w = 0.5 - 0.5 * Math.cos(phase + side * 1.57)
        return Qt.rgba(a.r + (b.r - a.r) * w, a.g + (b.g - a.g) * w, a.b + (b.b - a.b) * w, 1)
    }
    function side(i) {
        var all = (levels[0] + levels[2] + levels[3] + levels[4]) / 4
        return 0.2 + 0.04 * Math.sin(phase * 2 + i * 1.57) + 0.2 * Math.pow(levels[0], 1.5) + 0.06 * all + 0.05 * levels[i]
    }
    property color h0: hues[0]
    property color h1: hues[1]
    property color h2: hues[2]
    property color h3: hues[3]
    Behavior on h0 { ColorAnimation { duration: 1200 } }
    Behavior on h1 { ColorAnimation { duration: 1200 } }
    Behavior on h2 { ColorAnimation { duration: 1200 } }
    Behavior on h3 { ColorAnimation { duration: 1200 } }
    readonly property Item art: win.coverItem
    readonly property bool shown: !!art && art.visible && art.width > 0
    readonly property bool isAmbient: t.aura_mode === "Ambient"
    readonly property bool isGlow: t.aura_mode === "Glow"
    readonly property bool fullScreen: isGlow || isAmbient
    readonly property bool around: shown && !fullScreen
    readonly property point centre: {
        if (!shown) return Qt.point(0, 0)
        var x = art.width / 2, y = art.height / 2
        for (var i = art; i && i !== win.contentItem; i = i.parent) { x += i.x; y += i.y }
        return Qt.point(x, y)
    }

    function step(dt) {
        // 0.028s locks with 30Hz GPU clock; 0.095s (~10Hz) keeps Software aura smooth and light
        var minStep = win.nogpu ? 0.095 : 0.028
        owed += dt
        if (owed < minStep) return
        dt = owed; owed = 0
        if (s.playing) phase = (phase + dt * (isAmbient ? 0.24 : 0.35)) % (2 * Math.PI)
        var raw = core.lights(dt)
        var ease = t.aura_smooth ? 1 - Math.exp(-dt / t.aura_smooth) : 1
        var out = lvlBuf[lvlBack], anyLit = false, changed = false
        for (var i = 0; i < 5; i++) {
            var cur = levels[i]
            var next = Math.round((cur + (raw[i] - cur) * ease) * 256) / 256
            out[i] = next
            if (next > 0) anyLit = true
            if (next !== cur) changed = true
        }
        lit = anyLit
        if (changed) { levels = out; lvlBack = 1 - lvlBack }
        stepped()
    }

    Connections {
        target: win
        enabled: aura.visible && (s.playing || aura.lit)
        function onTick(dt) { aura.step(dt) }
    }
}
