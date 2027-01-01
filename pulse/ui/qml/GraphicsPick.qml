import QtQuick
import QtQuick.Layouts
import "."

// acceleration and processor are one choice: which chip draws the window, or none
Item {
    id: gx
    function shortName(n) { return String(n || "").replace(/\((?:TM|R)\)/gi, "").replace(/\s+/g, " ").trim() }
    readonly property bool several: gpuNames.length > 1
    readonly property string autoLabel: gpuNames.length ? "Auto (" + shortName(gpuNames[0]) + ")" : "Auto (GPU)"
    readonly property var names: (several ? [autoLabel].concat(gpuNames.map(shortName)) : [autoLabel]).concat(["No acceleration (CPU)"])
    readonly property int chosen: t.render !== "GPU" ? names.length - 1 : several ? Math.max(0, gpuNames.indexOf(t.gpu) + 1) : 0
    readonly property bool pending: t.render !== renderMode || (t.gpu || "") !== gpuStart
    function choose(i) {
        var off = i === names.length - 1
        core.setPref("render", off ? "No Acceleration" : "GPU")
        if (!off && several) core.setPref("gpu", i === 0 ? "" : gpuNames[i - 1])
    }
    readonly property bool flashed: prefsBox.flashKey === "gpu"
    function scrollHere() {
        if (!flashed) return
        Qt.callLater(() => {
            var p = gx.mapToItem(body, 0, 0)
            sheet.contentY = Math.max(0, Math.min(Math.max(0, sheet.contentHeight - sheet.height), p.y - 60))
        })
    }
    Component.onCompleted: scrollHere()
    onFlashedChanged: scrollHere()
    property real rowH: 46
    width: parent.width; height: implicitHeight; implicitHeight: rowH
    Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
        color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
        opacity: gx.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
    RowLayout { anchors.fill: parent; spacing: 10
        Row { spacing: 6; Layout.alignment: Qt.AlignVCenter
            Txt { text: "Graphics"; pt: 10; color: win.t.text; anchors.verticalCenter: parent.verticalCenter }
            Info { tip: "Pick a GPU or run on the CPU. " + (core.costs["gpu"] || ""); anchors.verticalCenter: parent.verticalCenter } }
        Item { Layout.fillWidth: true }
        Chip { visible: gx.pending; label: "Restart"; bg: win.t.accent; fg: win.t.on_accent; tip: "Restart to apply graphics change"; onClicked: core.act("restart") }
        Drop { Layout.preferredWidth: Math.min(292, Math.max(140, gx.width - 106)); Layout.alignment: Qt.AlignVCenter; model: gx.names; currentIndex: gx.chosen; onActivated: i => gx.choose(i) }
    }
}
