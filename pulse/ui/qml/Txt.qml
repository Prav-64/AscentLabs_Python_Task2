import QtQuick
import "."

Text { property real pt: 10; color: win.t.text; font.family: win.t.font; font.pointSize: pt * win.k; elide: Text.ElideRight; renderType: Text.NativeRendering; textFormat: Text.PlainText; verticalAlignment: Text.AlignVCenter }
