import QtQuick
import QtQuick.Controls.Basic
import "."

Popup {
    id: keyHelp; focus: true; objectName: "keyHelp"; anchors.centerIn: Overlay.overlay; modal: true; padding: 14
    width: Math.min(380 * win.k, win.width - 16); height: Math.min(keys.contentHeight + 28, win.height - 16)
    background: Rectangle { radius: 22 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    Shortcut { enabled: keyHelp.visible; sequences: core.keymap.help; onActivated: keyHelp.close(); onActivatedAmbiguously: keyHelp.close() }
    contentItem: ListView {
        id: keys; clip: true; spacing: 4; boundsBehavior: Flickable.StopAtBounds; ScrollBar.vertical: Rail {}
        Nav { view: keys }
        model: core.keyHelp
        footer: Chip { width: keys.width; label: "Edit shortcuts"; onClicked: { keyHelp.close(); prefsBox.cat = 6; prefsBox.open() } }
        delegate: Row { spacing: 12
            Txt { width: 90 * win.k; text: modelData[0]; font.bold: true; color: win.t.accent }
            Txt { width: Math.max(0, keys.width - 90 * win.k - 20); text: modelData[1] } }
    }
}
