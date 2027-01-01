import QtQuick
import QtQuick.Controls.Basic
import "."

ToolTip {
    id: tip; delay: 260; timeout: 8000; padding: 10; margins: 8
    width: Math.min(340, Math.ceil(ti.implicitWidth) + leftPadding + rightPadding + 2)
    x: {
        if (!parent) return 0
        var ideal = Math.round((parent.width - width) / 2)
        if (!visible) return ideal
        var left = parent.mapToItem(null, 0, 0).x
        return Math.round(Math.max(8 - left, Math.min(win.width - width - 8 - left, ideal)))
    }
    y: visible && parent && parent.mapToItem(null, 0, 0).y < implicitHeight + 14 ? parent.height + 6 : -implicitHeight - 6
    contentItem: Text {
        id: ti
        text: tip.text
        color: win.t.text
        font.family: win.t.font
        font.pointSize: 9 * win.k
        lineHeight: 1.24
        wrapMode: Text.WordWrap
    }
    background: Rectangle { radius: 10 * win.round; color: win.t.field; border.width: 1; border.color: Qt.alpha(win.t.text, 0.14) }
}
