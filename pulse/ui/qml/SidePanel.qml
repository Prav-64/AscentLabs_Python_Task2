import QtQuick
import QtQuick.Layouts
import "."

Rectangle {
    id: panel
    readonly property var views: ["Playlists", "Up next", "Related", "Lyrics"]
    readonly property string after: views[(views.indexOf(t.side_panel) + 1) % views.length]
    readonly property bool onRight: win.order.indexOf("side") === 2
    radius: 22 * win.round; color: win.glassy || t.aura ? Qt.alpha(t.card, 0.56) : t.card
    border.width: win.glassy ? 1 : 0; border.color: Qt.alpha(t.text, 0.09)
    NumberAnimation on opacity { from: 0; to: 1; duration: 240 * win.an }
    NumberAnimation on scale { from: 0.94; to: 1; duration: 300 * win.an; easing.type: Easing.OutCubic }
    RowLayout {
        id: header; x: 12; y: 12; width: parent.width - 24; height: 36; spacing: 6
        Rectangle {
            Layout.fillWidth: true; Layout.fillHeight: true; radius: 18 * win.round
            color: swap.containsMouse ? t.tonal : t.field
            Txt { anchors.centerIn: parent; text: t.side_panel; pt: 9.2; font.bold: true }
            Ico { anchors.right: parent.right; anchors.rightMargin: 10; anchors.verticalCenter: parent.verticalCenter; d: "M4 9h15l-4-4M20 15H5l4 4"; line: true; sz: 15; c: t.muted }
            Press { id: swap; onClicked: core.setPref("side_panel", panel.after) }
            Tip { visible: swap.containsMouse; text: "Switch to " + panel.after }
        }
        Chip {
            implicitWidth: 36; implicitHeight: 36
            label: panel.onRight ? "←" : "→"
            tip: panel.onRight ? "Move sidebar left." : "Move sidebar right."
            onClicked: win.openSide(t.side_panel, panel.onRight ? "left" : "right")
        }
        Chip {
            implicitWidth: 36; implicitHeight: 36
            label: "✕"; tip: "Hide sidebar."
            onClicked: core.setPref("side_panel", "Off")
        }
    }
    Loader {
        onLoaded: enter.restart()
        NumberAnimation on opacity { id: enter; from: 0; to: 1; duration: 200 * win.an }
        anchors.fill: parent; anchors.margins: 12; anchors.topMargin: header.height + 22
        sourceComponent: t.side_panel === "Lyrics" ? lyrics : t.side_panel === "Related" ? related : t.side_panel === "Up next" ? upnext : lists
    }
    Component { id: lists; Shelf {} }
    Component { id: upnext; UpNextView {} }
    Component { id: lyrics; LyricsView {} }
    Component { id: related; RelatedView {} }
}
