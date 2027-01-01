import QtQuick
import "."

Item {
    id: cs
    property string src: ""
    property bool incoming: true
    property real p: 1.0
    property real pc: Math.max(0, Math.min(1, p))
    property real dir: 1
    property string mode: "Parallax"
    property bool useOverlay: true
    property real pauseDim: 0
    readonly property bool ready: tile.ready

    anchors.fill: parent
    z: incoming ? 2 : 1
    visible: incoming || pc < 0.999

    Item {
        id: maskBox
        property bool masking: cs.mode === "Mask" && cs.incoming && cs.pc < 0.999
        y: 0; height: parent.height
        x: masking ? (cs.dir > 0 ? parent.width * (1 - cs.pc) : 0) : 0
        width: masking ? Math.max(1, parent.width * cs.pc) : parent.width
        clip: masking

        Item {
            width: cs.width; height: cs.height
            x: {
                if (maskBox.masking) return (cs.dir > 0 ? -maskBox.x : 0) + cs.dir * 24 * (1 - cs.pc)
                if (cs.mode === "Parallax") return cs.incoming ? cs.dir * cs.width * 0.36 * (1 - cs.p) : -cs.dir * cs.width * 0.22 * cs.p
                if (cs.mode === "Transform") return cs.incoming ? cs.dir * cs.width * 0.30 * (1 - cs.p) : -cs.dir * cs.width * 0.28 * cs.p
                return 0
            }
            scale: {
                if (cs.mode === "Off") return 1.0
                if (cs.mode === "Parallax") return cs.incoming ? (0.94 + 0.06 * cs.p) : (1.0 - 0.08 * cs.pc)
                if (cs.mode === "Mask") return cs.incoming ? (1.03 - 0.03 * cs.pc) : (1.0 - 0.05 * cs.pc)
                if (cs.mode === "Transform") return cs.incoming ? (0.88 + 0.12 * cs.p) : (1.0 - 0.12 * cs.pc)
                return cs.incoming ? (0.97 + 0.03 * cs.pc) : (1.0 - 0.03 * cs.pc)
            }
            rotation: cs.mode === "Transform" ? (cs.incoming ? cs.dir * 4.0 * (1 - cs.p) : -cs.dir * 4.0 * cs.p) : 0
            opacity: {
                if (cs.mode === "Off") return cs.incoming ? 1.0 : 0.0
                if (cs.mode === "Parallax") return cs.incoming ? Math.min(1.0, cs.pc * 2.1) : Math.max(0.0, 1.0 - cs.pc * 1.15)
                if (cs.mode === "Mask") return cs.incoming ? 1.0 : Math.max(0.0, 1.0 - Math.max(0.0, (cs.pc - 0.65) / 0.35))
                return cs.incoming ? cs.pc : (1.0 - cs.pc)
            }

            Art {
                id: tile; anchors.fill: parent; soft: win.t.thumb === "Blur"; source: cs.src; radius: win.t.radius; detail: 640
                dim: Math.max(cs.pauseDim, !cs.useOverlay ? 0 : cs.incoming ? (0.14 * (1 - cs.pc)) : (0.36 * cs.pc))
            }
        }
    }
}
