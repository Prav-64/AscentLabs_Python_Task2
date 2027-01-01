import QtQuick
import "."

Rectangle {
    id: card
    property string title; property string body
    width: parent.width; height: inner.height + 22; radius: (14) * win.round; color: win.t.field
    Column { id: inner; x: 14; y: 11; width: parent.width - 28; spacing: 4
        Txt { text: card.title; pt: 9.5; font.bold: true; color: win.t.accent }
        Txt { width: parent.width; text: card.body; wrapMode: Text.Wrap; elide: Text.ElideNone; pt: 8.8 } }
}
