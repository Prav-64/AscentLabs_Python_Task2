import QtQuick
import QtQuick.Effects
import "."

Item {
    id: ar
    property string source; property int detail: 400; property real radius: 18; property real dim: 0; property bool soft: false
    readonly property bool ready: (win.nogpu ? rounded.status : img.status) === Image.Ready
    readonly property real dpr: Screen.devicePixelRatio
    readonly property int imgCap: ar.soft ? 96 : ar.detail
    Image { id: img; anchors.fill: parent; clip: true; source: win.nogpu ? "" : ar.source; sourceSize: Qt.size(ar.imgCap, ar.imgCap); fillMode: Image.PreserveAspectCrop; asynchronous: true; cache: true; visible: false; smooth: true; mipmap: ar.detail > 128 }
    readonly property int boxW: Math.ceil(width * dpr / 8) * 8
    readonly property int boxH: Math.ceil(height * dpr / 8) * 8
    property int downloaded: 0
    Connections { target: core; enabled: win.nogpu
        function onCoverReady(address) { if (address === ar.source) ar.downloaded += 1 } }
    Image { id: rounded; anchors.fill: parent; visible: win.nogpu; asynchronous: true; smooth: true
        source: !win.nogpu || !ar.source || ar.width < 1 || ar.height < 1 || ar.downloaded < 0 ? "" : core.roundedCover(ar.source, ar.boxW, ar.boxH, Math.round(ar.radius * ar.dpr), ar.soft) }
    Rectangle { anchors.fill: parent; radius: ar.radius; color: "#000000"; opacity: ar.dim; visible: win.nogpu && ar.ready }
    Rectangle { id: mk; anchors.fill: parent; radius: ar.radius; visible: false; layer.enabled: !win.nogpu; layer.smooth: true }
    Rectangle { anchors.fill: parent; radius: ar.radius; color: win.t.tonal; visible: !ar.ready }
    MultiEffect { visible: !win.nogpu; anchors.fill: parent; source: img; blurEnabled: ar.soft; blur: 1; blurMax: 24; blurMultiplier: 1.0; autoPaddingEnabled: false; maskEnabled: true; maskSource: mk; maskThresholdMin: 0.5; maskSpreadAtMin: 1
        colorization: ar.dim; colorizationColor: "#000000"
        opacity: img.status === Image.Ready ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 110 } } }
}
