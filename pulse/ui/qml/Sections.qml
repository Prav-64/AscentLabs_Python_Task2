import QtQuick
import "."

Item {
    id: box
    property real gap: 28
    property real rowGap: 0
    property bool topAlign: false
    property bool rows: true
    readonly property int shown: {
        let n = 0
        for (let i = 0; i < children.length; i++)
            if (children[i].visible) n++
        return n
    }
    readonly property int columns: Math.max(1, Math.min(shown, Math.floor((width + gap) / (300 * win.k + gap))))
    readonly property real cell: Math.max(0, Math.floor((width - gap * (columns - 1)) / columns))

    width: parent.width

    function place() {
        const items = []
        for (let i = 0; i < children.length; i++) {
            const c = children[i]
            if (c.visible) items.push(c)
        }
        let y = 0
        if (columns === 2) {
            for (let i = 0; i < items.length; i += 2) {
                const left = items[i]
                const right = i + 1 < items.length ? items[i + 1] : null
                if (Math.abs(left.width - cell) > 0.5) left.width = cell
                if (right && Math.abs(right.width - cell) > 0.5) right.width = cell
                const lh = Math.max(left.height, left.implicitHeight || 0)
                const rh = right ? Math.max(right.height, right.implicitHeight || 0) : 0
                const rowH = right ? Math.max(lh, rh) : lh
                left.x = 0
                left.y = box.topAlign ? y : y + Math.round((rowH - lh) / 2)
                if (right) {
                    right.x = cell + gap
                    right.y = box.topAlign ? y : y + Math.round((rowH - rh) / 2)
                }
                y += rowH + rowGap
            }
        } else {
            // Single column keeps left-column controls grouped together before right-column controls.
            const ordered = []
            for (let i = 0; i < items.length; i += 2) ordered.push(items[i])
            for (let i = 1; i < items.length; i += 2) ordered.push(items[i])
            for (let i = 0; i < ordered.length; i++) {
                const c = ordered[i]
                if (Math.abs(c.width - cell) > 0.5) c.width = cell
                const ch = Math.max(c.height, c.implicitHeight || 0)
                c.x = 0
                c.y = y
                y += ch + rowGap
            }
        }
        const nextH = Math.max(0, y - rowGap)
        if (implicitHeight !== nextH) implicitHeight = nextH
        if (height !== nextH) height = nextH
    }
    function later() { if (visible && typeof place === "function") Qt.callLater(place) }

    property var known: []
    function hook() {
        for (let i = 0; i < children.length; i++) {
            const c = children[i]
            if (known.indexOf(c) >= 0) continue
            known.push(c)
            c.heightChanged.connect(later)
            c.visibleChanged.connect(later)
        }
        later()
    }

    onCellChanged: later()
    onChildrenChanged: hook()
    Component.onCompleted: hook()
}
