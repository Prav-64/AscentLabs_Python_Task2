import QtQuick
import QtQuick.Controls.Basic
import "."

ComboBox {
    id: dd
    leftPadding: 6
    readonly property int longest: { var n = 0; for (var i = 0; i < count; i++) n = Math.max(n, String(textAt(i)).length); return n }
    background: Rectangle { implicitHeight: 38; radius: 19 * win.round; color: win.t.field; border.width: dd.hovered ? 1 : 0; border.color: win.t.accent }
    contentItem: Txt { leftPadding: 8; text: dd.displayText; pt: 9.5 }
    popup: Popup {
        y: dd.height + 4; width: Math.max(dd.width, Math.min(dd.longest * 7.5 * win.k + 40, win.width - 32)); padding: 6; margins: 8
        height: Math.min(contentItem.contentHeight + 12, 220)
        background: Rectangle { radius: 19 * win.round; color: win.t.field; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
        contentItem: ListView { ScrollBar.vertical: Rail { topPadding: 2; bottomPadding: 2 } clip: true; spacing: 2; boundsBehavior: Flickable.StopAtBounds; model: dd.popup.visible ? dd.delegateModel : null; currentIndex: dd.highlightedIndex }
    }
    delegate: ItemDelegate {
        id: opt
        width: ListView.view.width; height: 34; padding: 0; leftPadding: 12; rightPadding: 12
        highlighted: dd.highlightedIndex === index
        background: Rectangle { radius: 13 * win.round; color: opt.highlighted ? win.t.tonal : "transparent" }
        contentItem: Txt { text: modelData; pt: 9.5; color: dd.currentIndex === index ? win.t.accent : win.t.text }
    }
}
