import QtQuick
import QtQuick.Effects
import "."

Item {
    id: col
    property var arts: []
    property real radius: 10
    Item { id: tiles; anchors.fill: parent; visible: win.nogpu; layer.enabled: !win.nogpu
        Rectangle { anchors.fill: parent; color: win.t.line
            Txt { anchors.centerIn: parent; text: "♪"; pt: 16; color: win.t.muted; visible: !col.arts.length } }
        Image { anchors.fill: parent; visible: col.arts.length === 1; source: col.arts.length === 1 ? col.arts[0] : ""; sourceSize: Qt.size(120, 120); fillMode: Image.PreserveAspectCrop; asynchronous: true }
        Grid { anchors.fill: parent; columns: 2; rows: 2; spacing: 0; visible: col.arts.length >= 2
            Repeater { model: col.arts.length >= 2 ? 4 : 0
                Image { width: col.width / 2; height: col.height / 2; source: col.arts[index % col.arts.length]; sourceSize: Qt.size(96, 96); fillMode: Image.PreserveAspectCrop; asynchronous: true } } } }
    Rectangle { id: cmask; anchors.fill: parent; radius: col.radius; visible: false; layer.enabled: true; layer.smooth: true }
    MultiEffect { visible: !win.nogpu; anchors.fill: parent; source: tiles; maskEnabled: true; maskSource: cmask; maskThresholdMin: 0.5; maskSpreadAtMin: 1 }
}
