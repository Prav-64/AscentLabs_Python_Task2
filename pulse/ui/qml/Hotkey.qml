import QtQuick
import "."

Shortcut {
    enabled: !win.typing && !win.capturing && !win.covered
    // Qt reports "ambiguously" when two spellings of one Shift symbol match the same press.
    onActivatedAmbiguously: activated()
}
