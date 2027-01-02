import QtQuick
import QtQuick.Controls.Basic
import "."

ListView {
    id: ls
    property point mouse: Qt.point(-1, -1)
    property bool dragging: false
    property bool muted: false
    property bool externalHover: false
    property int gutter: 12
    property bool corner: true
    signal userScrolled
    readonly property bool overflow: contentHeight > height + 1
    readonly property bool nearBar: !dragging && !muted && mouse.x >= width - gutter - 14
    readonly property Item hoverItem: {
        var cy = contentY
        if (mouse.x < 0 || mouse.x >= width - gutter || count < 1 || dragging || muted) return null
        return itemAt(mouse.x + contentX, mouse.y + cy)
    }
    onMovementStarted: userScrolled()
    onMutedChanged: mouse = Qt.point(-1, -1)
    WheelHandler { target: null; blocking: false; onWheel: event => { event.accepted = false; ls.userScrolled() } }
    HoverHandler {
        // Defer hover tracking when a parent MouseArea owns pointer events (prevents resetting mouse to -1)
        enabled: ls.visible && !win.quiet && !ls.muted && !ls.externalHover
        blocking: false
        onPointChanged: ls.mouse = Qt.point(point.position.x, point.position.y)
        onHoveredChanged: if (!hovered) ls.mouse = Qt.point(-1, -1)
    }
    clip: true; boundsBehavior: Flickable.StopAtBounds; reuseItems: true
    ScrollBar.vertical: Rail { width: ls.gutter; onPressedChanged: if (pressed) ls.userScrolled() }
    Nav { view: ls; gutter: ls.gutter; corner: ls.corner; onMoved: ls.userScrolled() }
}
