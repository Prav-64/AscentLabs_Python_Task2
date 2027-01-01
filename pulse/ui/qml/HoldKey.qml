import QtQuick
import "."

// a shortcut only reports presses, so the release comes from the window: released before a repeat is a tap
Hotkey {
    id: key
    signal tapped()
    signal held()
    property bool down: false
    property real stepped: 0
    function step(name, all) { core.setPref(name, all[(all.indexOf(t[name]) + 1) % all.length]) }
    onActivated: {
        if (!down) { down = true; stepped = 0; return }
        const now = Date.now()
        if (now - stepped > 700) { stepped = now; held() }
    }
    property Connections release: Connections {
        target: core
        function onKeyUp() {
            if (!key.down) return
            key.down = false
            if (!key.stepped) key.tapped()
        }
    }
    // the release goes elsewhere if focus leaves mid-press
    property Connections focus: Connections {
        target: win
        function onActiveChanged() { key.down = false }
    }
}
