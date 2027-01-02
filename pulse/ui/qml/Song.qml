import QtQuick
import QtQuick.Effects
import QtQuick.Layouts
import "."

Rectangle {
    id: sr
    property var d: ({}); property bool active: false; property bool numbered: false
    signal clicked
    signal ask
    signal twice
    signal held
    property bool doubles: false
    width: ListView.view.width - (ListView.view.gutter || 0); readonly property bool tight: win.t.density === "Compact"
    height: tight ? Math.max(42, 44 * win.k) : Math.max(52, 54 * win.k); radius: (13) * win.round
    readonly property bool hot: sr.managed ? (!!ListView.view && ListView.view.hoverItem === sr) : rowHover.hovered
    color: hot ? win.t.hover : "transparent"
    Rectangle { anchors.fill: parent; radius: parent.radius; visible: sr.active
        gradient: Gradient { orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Qt.alpha(win.t.accent, 0.30) }
            GradientStop { position: 0.55; color: Qt.alpha(win.t.accent, 0.11) }
            GradientStop { position: 1; color: Qt.alpha(win.t.accent, 0.0) } } }
    property bool managed: false
    property bool blocked: false
    readonly property real hidden: {
        var v = ListView.view
        if (!v || height <= 0 || win.an === 0) return 0
        var top = y - v.contentY
        var part = (Math.min(top + height, v.height) - Math.max(top, 0)) / height
        return 1 - Math.max(0, Math.min(1, part))
    }
    readonly property bool expBlocked: !!win.t.block_explicit && !!sr.d.explicit
    readonly property bool useBlur: !win.nogpu && win.t.fx_quality === "High" && hidden > 0.001 && hidden < 0.999
    layer.enabled: useBlur
    readonly property real fade: (useBlur ? 1 : (1 - hidden) * (1 - hidden)) * (sr.expBlocked ? 0.36 : 1)
    opacity: fade
    layer.smooth: true
    layer.effect: MultiEffect { blurEnabled: true; blur: sr.hidden * 0.7; blurMax: 24; autoPaddingEnabled: false
        maskEnabled: true; maskSource: melt; maskThresholdMin: 0.5; maskSpreadAtMin: 1 }
    readonly property real cutTop: ListView.view ? ListView.view.contentY - y : 0
    readonly property real cutBottom: ListView.view ? y + height - ListView.view.contentY - ListView.view.height : 0
    Item { id: melt; width: sr.width; height: sr.height; visible: false; layer.enabled: sr.useBlur
        readonly property bool up: sr.cutTop > sr.cutBottom
        Item { width: parent.width; height: parent.height; rotation: melt.up ? 0 : 180
            Rectangle { y: melt.up ? sr.cutTop : sr.cutBottom; width: parent.width; height: sr.height * 0.9
                gradient: Gradient { GradientStop { position: 0; color: Qt.rgba(1, 1, 1, Math.max(0, 1 - sr.hidden * 2.5)) } GradientStop { position: 1; color: "white" } } }
            Rectangle { y: (melt.up ? sr.cutTop : sr.cutBottom) + sr.height * 0.9; width: parent.width; height: sr.height; color: "white" } } }
    HoverHandler { id: rowHover; enabled: !sr.managed && !sr.blocked; cursorShape: Qt.PointingHandCursor }
    TapHandler { enabled: !sr.managed && !sr.blocked; longPressThreshold: 0.42; exclusiveSignals: sr.doubles ? TapHandler.SingleTap | TapHandler.DoubleTap : TapHandler.NotExclusive
        onTapped: if (!sr.doubles) sr.clicked()
        onSingleTapped: if (sr.doubles) sr.clicked()
        onDoubleTapped: if (sr.doubles) sr.twice()
        onLongPressed: sr.held() }
    TapHandler { enabled: !sr.managed && !sr.blocked; acceptedButtons: Qt.RightButton; onTapped: sr.ask() }
    RowLayout {
        anchors.fill: parent; anchors.leftMargin: 8; anchors.rightMargin: 8; spacing: 12
        Art { Layout.preferredWidth: sr.tight ? 34 : 42; Layout.preferredHeight: sr.tight ? 34 : 42; radius: (7) * win.round; detail: 84; source: sr.d.art || sr.d.thumb || ""; dim: sr.expBlocked ? 0.65 : sr.active ? 0.55 : sr.hot ? 0.45 : 0
            Ico { anchors.centerIn: parent; visible: sr.hot && !sr.active; d: "M8 5v14l11-7z"; c: "#ffffff"; sz: sr.tight ? 18 : 22 }
            Ico { anchors.centerIn: parent; visible: sr.active && !!win.s.buffering; sz: sr.tight ? 18 : 22; line: true; c: "#ffffff"; d: "M12 3a9 9 0 0 1 9 9"
                RotationAnimation on rotation { running: sr.active && !!win.s.buffering && !win.quiet; from: 0; to: 360; duration: 750; loops: Animation.Infinite } }
            Wave { anchors.centerIn: parent; visible: sr.active && !win.s.buffering; live: !!win.s.playing; scale: sr.tight ? 0.85 : 1 } }
        ColumnLayout { Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 1
            Marquee { Layout.fillWidth: true; text: sr.d.title || ""; bold: sr.active; fg: sr.active ? win.t.accent : win.t.text }
            Marquee { Layout.fillWidth: true; text: sr.d.artist || ""; pt: 9; fg: win.t.muted } }
        EBadge { opacity: sr.d.explicit ? 1 : 0 }
        TextMetrics { id: tm; font.family: win.t.font; font.pointSize: 8.5 * win.k; text: "0:00" }
        Txt { Layout.preferredWidth: Math.max(Math.ceil(tm.advanceWidth) + 1, implicitWidth); horizontalAlignment: Text.AlignRight; text: sr.d.dur || ""; pt: 8.5; color: win.t.muted }
        Rectangle { opacity: sr.d.cached ? 1 : 0; implicitWidth: 7; implicitHeight: 7; radius: (4) * win.round; color: win.t.accent }
    }
    Tip { visible: sr.expBlocked && sr.hot; text: "Skipped while Block E songs is on. Change it under Settings → Audio." }
}
