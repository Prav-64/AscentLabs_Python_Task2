import QtQuick
import "."

Item {
    Hotkey { sequences: core.keymap.toggle; onActivated: core.act("toggle") }
    Hotkey { sequences: core.keymap.next; onActivated: core.act("next") }
    Hotkey { sequences: core.keymap.prev; onActivated: core.act("prev") }
    Hotkey { sequences: core.keymap.back5; onActivated: win.skip(-5) }
    Hotkey { sequences: core.keymap.forward5; onActivated: win.skip(5) }
    // Escape steps back one level when no popup is open: full screen first, then the side page on narrow windows
    Shortcut {
        sequence: "Escape"
        enabled: !win.typing && !win.capturing && !win.covered && (win.visibility === Window.FullScreen || (!win.wide && main.showRight))
        onActivated: win.visibility === Window.FullScreen ? win.showNormal() : win.goPage(0)
    }
    HoldKey { sequences: core.keymap.visualizer; onTapped: core.setPref("viz_on", !t.viz_on)
        onHeld: { core.setPref("viz_on", true); step("viz_style", core.options.vizStyles) } }
    HoldKey { sequences: core.keymap.aura; onTapped: core.setPref("aura", !t.aura)
        onHeld: { core.setPref("aura", true); step("aura_mode", core.options.auraModes) } }
    Hotkey { sequences: core.keymap.theme; onActivated: {
        var modes = core.options.themes
        var idx = Math.max(0, modes.indexOf(t.theme_mode))
        core.act("theme", (idx + 1) % modes.length)
    } }
    Hotkey { sequences: core.keymap.favourite; onActivated: core.toggleFavourite() }
    Hotkey { sequences: core.keymap.speed_reset; onActivated: core.setSpeed(1.0) }
    Hotkey { sequences: core.keymap.lyrics; enabled: !win.typing && !win.mini && !win.capturing && !win.covered; onActivated: win.goPage(win.tab === 2 ? 1 : 2) }
    Hotkey { sequences: core.keymap.related; enabled: !win.typing && !win.mini && !win.capturing && !win.covered; onActivated: win.goPage(win.tab === 3 ? 1 : 3) }
    Hotkey { sequences: core.keymap.playlists; enabled: !win.typing && !win.capturing && (!win.covered || plBox.visible); onActivated: plBox.visible ? plBox.close() : win.openLists() }
    Hotkey { sequences: core.keymap.dashboard; enabled: !win.typing && !win.capturing && (!win.covered || startBox.visible); onActivated: startBox.visible ? startBox.close() : startBox.open() }
    Hotkey { sequences: core.keymap.settings; enabled: !win.typing && !win.capturing && (!win.covered || prefsBox.visible); onActivated: prefsBox.visible ? prefsBox.close() : prefsBox.open() }
    Hotkey { sequences: core.keymap.mini_toggle; onActivated: {
        if (win.visibility === Window.FullScreen) win.showNormal()
        if (win.mini) { win.width = 1040; win.height = 720 } else { win.width = 640; win.height = 260 }
    } }
    Hotkey { sequence: "Home"; onActivated: win.jump(0) }
    Hotkey { sequence: "0"; onActivated: win.jump(0) }
    Hotkey { sequence: "1"; onActivated: win.jump(1) }
    Hotkey { sequence: "2"; onActivated: win.jump(2) }
    Hotkey { sequence: "3"; onActivated: win.jump(3) }
    Hotkey { sequence: "4"; onActivated: win.jump(4) }
    Hotkey { sequence: "5"; onActivated: win.jump(5) }
    Hotkey { sequence: "6"; onActivated: win.jump(6) }
    Hotkey { sequence: "7"; onActivated: win.jump(7) }
    Hotkey { sequence: "8"; onActivated: win.jump(8) }
    Hotkey { sequence: "9"; onActivated: win.jump(9) }
    Hotkey { sequences: core.keymap.slower; onActivated: win.stepSpeed(-1) }
    Hotkey { sequences: core.keymap.faster; onActivated: win.stepSpeed(1) }
    Hotkey { sequences: core.keymap.fullscreen; onActivated: win.visibility === Window.FullScreen ? win.showNormal() : win.showFullScreen() }
    Hotkey { sequences: core.keymap.shuffle; onActivated: core.act("shuffle") }
    Hotkey { sequences: core.keymap.repeat; onActivated: core.act("repeat") }
    Hotkey { sequences: core.keymap.mute; onActivated: core.mute() }
    Hotkey { sequences: core.keymap.volume_up; onActivated: core.volume(Math.min(1, s.volume + 0.05)) }
    Hotkey { sequences: core.keymap.volume_down; onActivated: core.volume(Math.max(0, s.volume - 0.05)) }
    Hotkey { sequences: core.keymap.search; enabled: !win.typing && !win.mini && !win.capturing && !win.covered; onActivated: { win.goPage(1); Qt.callLater(box.forceActiveFocus) } }
    Hotkey { sequences: ["F5"]; onActivated: core.resetAll() }
    Hotkey { sequences: core.keymap.help; enabled: !win.typing && !win.capturing && (!win.covered || keyHelp.visible); onActivated: keyHelp.visible ? keyHelp.close() : keyHelp.open() }
}
