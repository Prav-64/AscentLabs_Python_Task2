import QtQuick
import QtQuick.Controls.Basic
import Pulse 1.0
import "."

Item {
    id: viz
    property Item stage
    readonly property bool bars: t.viz_style === "Bars"
    readonly property bool dots: t.viz_style === "Dots"
    readonly property bool mirror: t.viz_style === "Mirror"
    readonly property bool ribbon: t.viz_style === "Ribbon"
    readonly property int count: t.viz_count
    readonly property var flow: t.viz_flow === "Fluid" ? [14, 5.5] : t.viz_flow === "Instant" ? [90, 60] : [36, 22]
    readonly property real gapPx: t.viz_gap === "Tight" ? 1 : t.viz_gap === "Wide" ? 6 : 3
    readonly property real smoothW: t.viz_gap === "Tight" ? 0.14 : t.viz_gap === "Wide" ? 0.32 : 0.25
    readonly property real floatAmt: bars ? 0.5 : 0
    readonly property real dip: bars && t.viz_overlap ? stage.height * 0.24 * floatAmt : 0
    readonly property real slot: width / count
    readonly property int pitch: Math.max(1, Math.floor(slot))
    readonly property real barGap: Math.min(gapPx, Math.floor(pitch / 2))
    readonly property real barW: Math.max(1, pitch - barGap)
    readonly property real barStartX: Math.floor((width - pitch * count + barGap) / 2)
    readonly property real reach: Math.max(0, height - 4)
    readonly property real space: t.viz_gap === "Normal" ? Math.min(3, slot * 0.3) : Math.min(gapPx, slot * 0.5)
    readonly property real shapeW: Math.max(1, Math.floor(slot - space))
    property var v: []
    property var soft: []
    property var trail: []
    property bool moving: false
    property var pool: [[], [], [], []]
    property var mid: []
    property int back: 0

    property real shown: t.fx_quality !== "Off" && !!t.viz_on && s.volume > 0 ? 1 : 0
    Behavior on shown { NumberAnimation { duration: 360 * win.an; easing.type: Easing.InOutCubic } }
    property real motion: s.playing ? 1 : 0
    Behavior on motion { NumberAnimation { duration: 480 * win.an; easing.type: Easing.InOutCubic } }
    visible: shown > 0.004 && (motion > 0.004 || moving)
    // fade smoothly down to resting invisibility on pause so bars never hang frozen
    opacity: t.viz_alpha * win.live * shown * motion
    anchors.bottom: stage.bottom
    anchors.bottomMargin: 14; anchors.horizontalCenter: stage.horizontalCenter
    width: stage.width * Math.min(0.95, t.viz_width)
    height: Math.max(0, Math.min(stage.height - 28, stage.height * (t.viz_area === "Bottom" ? 0.43 : 0.86) * t.viz_gain))

    function step(dt) {
        var goal = s.playing ? core.levels() : []
        var up = 1 - Math.exp(-dt * flow[0])
        var down = 1 - Math.exp(-dt * (s.playing ? flow[1] : Math.max(9.0, flow[1] * 0.45)))
        var next = pool[back], tail = pool[back + 2], busy = false
        next.length = tail.length = mid.length = count
        var lead = 1 - Math.exp(-dt * flow[0] * 2)
        var follow = 1 - Math.exp(-dt * (s.playing ? Math.min(5.0, flow[1] * 0.6) : 11.0))
        for (var i = 0; i < count; i++) {
            var at = i * 31 / (count - 1), lo = Math.floor(at), mix = at - lo
            var to = (goal[lo] || 0) * (1 - mix) + (goal[Math.min(31, lo + 1)] || 0) * mix
            var now = v[i] || 0
            if (bars) to = mid[i] = (soft[i] || 0) + (to - (soft[i] || 0)) * lead
            var val = now + (to - now) * (to > now ? up : down)
            if (!s.playing && val < 0.004) val = 0
            var old = trail[i] || 0
            if (bars) {
                var tv = old + (val - old) * follow
                tail[i] = (!s.playing && Math.abs(tv) < 0.004) ? 0 : tv
            } else {
                tail[i] = val
            }
            if (val > 0.002 || (bars && Math.abs(val - tail[i]) > 0.002)) busy = true
            next[i] = val
        }
        moving = busy; soft = mid
        var px = Math.max(1, height)
        var same = next.length === v.length
        if (same) {
            for (var j = 0; j < next.length; j++) {
                if (Math.round(next[j] * px) !== Math.round(v[j] * px) || (bars && Math.round(tail[j] * px) !== Math.round(trail[j] * px))) {
                    same = false; break
                }
            }
        }
        if (same) return
        trail = tail; v = next; back = 1 - back
        if (!win.nogpu && fx.item) fx.item.load(next)
        if (win.nogpu && swFx.item) pushSw()
    }
    function pushSw() {
        if (swFx.item) swFx.item.load(viz.dots ? 1 : viz.mirror ? 2 : viz.ribbon ? 3 : 0, viz.v, viz.trail, viz.count, viz.bars ? viz.gapPx : (t.viz_gap === "Normal" ? -1 : viz.gapPx), viz.smoothW, viz.dip, viz.floatAmt, viz.tint(0), viz.dip)
    }
    onBarsChanged: if (win.nogpu) pushSw()
    onDotsChanged: if (win.nogpu) pushSw()
    onMirrorChanged: if (win.nogpu) pushSw()
    onRibbonChanged: if (win.nogpu) pushSw()
    onDipChanged: if (win.nogpu) pushSw()
    onHeightChanged: if (win.nogpu) pushSw()
    onWidthChanged: if (win.nogpu) pushSw()
    readonly property color tintColor: win.fxHues[0]
    onTintColorChanged: if (win.nogpu) pushSw()
    function tint(i) {
        return tintColor
    }
    Connections {
        target: win
        enabled: viz.shown > 0.004 && (s.playing || viz.moving || viz.motion > 0.004)
        function onTick(dt) { viz.step(dt) }
    }

    Item {
        anchors.fill: parent
        Loader { id: fx; anchors.fill: parent; anchors.topMargin: -40; anchors.bottomMargin: -40; active: viz.visible && !win.nogpu && !viz.bars
            onLoaded: if (item) item.load(viz.v)
            sourceComponent: ShaderEffect {
                function pack(list, from) {
                    for (var i = 0; i < 16; i++) scratch[i] = list[from + i] || 0
                    return Qt.matrix4x4(...scratch)
                }
                readonly property var scratch: new Array(16)
                function load(now) {
                    a = pack(now, 0); b = pack(now, 16)
                    if (now.length > 32) { c = pack(now, 32); d = pack(now, 48) }
                }
                property matrix4x4 a: pack([], 0)
                property matrix4x4 b: a
                property matrix4x4 c: a
                property matrix4x4 d: a
                property size area: Qt.size(width, height)
                property real count: viz.count
                property real mode: viz.dots ? 1 : viz.mirror ? 2 : viz.ribbon ? 3 : 0
                property real gapPx: t.viz_gap === "Normal" ? -1 : viz.gapPx
                property real smoothW: viz.smoothW
                property color tint: viz.tint(0)
                mesh: GridMesh { resolution: Qt.size(2 * viz.count - 1, 1) }
                vertexShader: "../viz.vert.qsb"
                fragmentShader: "../viz.frag.qsb"
            }
        }

        Repeater { model: !win.nogpu && viz.visible && viz.bars ? viz.count : 0
            Rectangle {
                readonly property real level: viz.v[index] || 0
                width: viz.barW
                height: Math.round(4 + level * viz.reach)
                x: viz.barStartX + index * viz.pitch
                readonly property real drift: (level - (viz.trail[index] || 0)) * viz.reach * viz.floatAmt * 2
                y: viz.height - height + Math.round(Math.max(height - viz.height, Math.min(viz.dip, drift)))
                radius: Math.min(2, width / 2)
                color: viz.tint(index)
            }
        }

        Loader {
            id: swFx
            anchors.fill: parent
            anchors.bottomMargin: -viz.dip
            active: win.nogpu && viz.visible
            onLoaded: viz.pushSw()
            sourceComponent: SwViz {}
        }
    }
}
