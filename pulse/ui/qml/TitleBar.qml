import QtQuick
import QtQuick.Controls.Basic
import "."

Item {
    // above every popup, so the window buttons work on the first click
    parent: Overlay.overlay; z: 1000
    visible: ownBar; width: parent.width; height: win.bar
    MouseArea { anchors.fill: parent
        onPositionChanged: if (pressed) win.startSystemMove()
        onDoubleClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized() }
    Image { x: 16; anchors.verticalCenter: parent.verticalCenter; width: 18; height: 18; sourceSize: Qt.size(256, 256); source: win.logo; cache: false; mipmap: true }
    Txt { x: 42; height: parent.height; text: "Pulse Player"; pt: 9; color: win.t.muted }
    Row { anchors.right: parent.right
        WinBtn { d: "M5 12H19"; tip: "Minimise"; onClicked: win.showMinimized() }
        WinBtn { tip: win.visibility === Window.Maximized ? "Restore" : "Maximise"; d: win.visibility === Window.Maximized ? "M5 8H16V19H5zM8 8V5H19V16H16" : "M5 5H19V19H5z"
            onClicked: win.visibility === Window.Maximized ? win.showNormal() : win.showMaximized() }
        WinBtn { d: "M6 6L18 18M18 6L6 18"; tip: "Close"; over: "#c42b1c"; onClicked: win.close() } }
    MouseArea { width: parent.width - 138; height: 5; cursorShape: Qt.SizeVerCursor; onPressed: win.startSystemResize(Qt.TopEdge) }
}
