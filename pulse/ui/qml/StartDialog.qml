import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: startBox; focus: true; objectName: "startBox"
    property string greeting
    property var info: ({next: [], shelf: [], songs: [], artists: []})
    // text and tiles grow with the window, nothing is scaled so glyphs stay sharp
    readonly property real zoom: Math.max(0.9, Math.min(1.35, Math.min(height / (win.unit * 36), width / (win.unit * 52))))
    readonly property real u: win.unit * zoom
    readonly property real gap: u * 0.7
    readonly property real edge: Math.round(Math.max(12, Math.min(width, height) * 0.04))
    function reload() {
        var hour = new Date().getHours()
        greeting = hour < 5 ? "Up late" : hour < 12 ? "Good morning" : hour < 17 ? "Good afternoon" : "Good evening"
        info = core.dashboard()
    }
    onAboutToShow: reload()
    // covers the whole window, title bar included, so both share one backdrop. The window buttons stay on top.
    parent: Overlay.overlay; x: 0; y: 0; width: parent.width; height: parent.height; closePolicy: Popup.CloseOnEscape
    padding: 0; topPadding: win.bar
    enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 200 * win.an; easing.type: Easing.OutCubic } }
    exit: Transition { NumberAnimation { property: "opacity"; from: 1; to: 0; duration: 140 * win.an } }
    background: Rectangle { color: win.t.bg
        Art { anchors.fill: parent; source: s.art || ""; soft: true; detail: 64; radius: 0; dim: 0.72; visible: !!s.art } }

    component Label: Txt { property real size: 9; pt: size * startBox.zoom; Layout.fillWidth: true; Layout.minimumWidth: 0 }
    component Panel: Rectangle {
        default property alias inside: stack.data
        radius: 20 * win.round; color: Qt.alpha(win.t.card, 0.55)
        implicitHeight: stack.implicitHeight + 2 * startBox.gap
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
        ColumnLayout { id: stack; x: startBox.gap; width: parent.width - 2 * x; anchors.verticalCenter: parent.verticalCenter; spacing: 6 }
    }
    component Ranking: Rectangle {
        id: rank
        property string title
        property var rows: []
        readonly property real line: startBox.u * 1.15
        radius: 20 * win.round; color: Qt.alpha(win.t.card, 0.55); clip: true
        implicitHeight: 2 * startBox.gap + 4 * line
        Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1; Layout.minimumWidth: 0
        Column {
            x: startBox.gap; y: startBox.gap; width: parent.width - 2 * x
            Label { width: parent.width; height: rank.line * 1.3; size: 11; font.bold: true; text: rank.title }
            Label { width: parent.width; visible: !rank.rows || !rank.rows.length; size: 8.5; color: win.t.muted; text: "Play a few songs and they show up here." }
            Repeater {
                model: (rank.rows || []).slice(0, Math.max(0, Math.floor((rank.height - 2 * startBox.gap) / rank.line - 1.3)))
                RowLayout {
                    width: parent.width; height: rank.line; spacing: 8
                    Label { text: modelData.name }
                    Label { Layout.fillWidth: false; text: modelData.note; size: 8.5; color: win.t.muted }
                }
            }
        }
    }

    contentItem: Item {
        id: view
        ColumnLayout {
            id: body
            readonly property bool narrow: view.width < startBox.u * 36
            // short windows drop the extras first
            readonly property bool stats: view.height > startBox.u * (narrow ? 36 : 25)
            readonly property bool ranks: view.height > startBox.u * (narrow ? 50 : 33)
            anchors.fill: parent; anchors.margins: startBox.edge
            spacing: startBox.gap

            RowLayout {
                Layout.fillWidth: true; spacing: startBox.gap
                ColumnLayout {
                    Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 0
                    Label { text: startBox.greeting; size: body.narrow ? 17 : 22; font.bold: true }
                    Label { size: 9.5; color: win.t.muted
                        text: (startBox.info.waiting > 0 ? startBox.info.waiting + " waiting in your queue, about " + startBox.info.left + " min" : "Your queue is empty after this song") + "  ·  " + (startBox.info.library || "") }
                }
                IconBtn { Layout.alignment: Qt.AlignTop; d: "M6 6L18 18M18 6L6 18"; line: true; sz: 20; tip: "Close"; onClicked: startBox.close() }
            }

            GridLayout {
                Layout.fillWidth: true; columns: body.narrow ? 1 : 2; columnSpacing: startBox.gap; rowSpacing: startBox.gap
                Panel {
                    visible: !!s.uid; Layout.fillHeight: false; Layout.alignment: Qt.AlignTop
                    Layout.preferredHeight: body.narrow ? implicitHeight : Math.max(implicitHeight, next.implicitHeight)
                    RowLayout {
                        Layout.fillWidth: true; spacing: startBox.gap
                        Art { Layout.preferredWidth: startBox.u * 6; Layout.preferredHeight: startBox.u * 6; source: s.art || ""; detail: 440; radius: 14 * win.round }
                        ColumnLayout {
                            Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 6
                            Marquee { Layout.fillWidth: true; text: s.title; pt: 15 * startBox.zoom; bold: true }
                            Marquee { Layout.fillWidth: true; text: s.artist; pt: 10 * startBox.zoom; fg: win.t.muted }
                            Chip { label: s.playing ? "Back to player" : p.pos > 0 ? "Resume " + p.at : "Play"; bg: win.t.accent; fg: win.t.on_accent
                                onClicked: { if (!s.playing) core.act("toggle"); startBox.close() } }
                        }
                    }
                }
                Panel {
                    id: next
                    visible: (!body.narrow || body.stats) && !!startBox.info.next && startBox.info.next.length > 0
                    Layout.fillHeight: false; Layout.alignment: Qt.AlignTop
                    Layout.preferredHeight: body.narrow ? implicitHeight : Math.max(implicitHeight, startBox.u * 6 + 2 * startBox.gap)
                    Label { size: 11; font.bold: true; text: "Up next" }
                    Repeater {
                        model: startBox.info.next
                        Rectangle {
                            Layout.fillWidth: true; implicitHeight: names.implicitHeight + 8; radius: 10 * win.round
                            color: pick.containsMouse ? Qt.alpha(win.t.text, 0.07) : "transparent"
                            Art { id: thumb; x: 4; anchors.verticalCenter: parent.verticalCenter; width: parent.height - 8; height: width; source: modelData.art; radius: 6 * win.round }
                            Column {
                                id: names; x: thumb.width + 14; width: parent.width - x - 4; anchors.verticalCenter: parent.verticalCenter
                                Txt { width: parent.width; text: modelData.title; pt: 9 * startBox.zoom; font.bold: true }
                                Txt { width: parent.width; text: modelData.artist; pt: 8 * startBox.zoom; color: win.t.muted }
                            }
                            Press { id: pick; onClicked: { core.act("play", modelData.index); startBox.close() } }
                        }
                    }
                }
            }

            GridLayout {
                visible: body.stats; Layout.fillWidth: true; columns: body.narrow ? 3 : 5; columnSpacing: startBox.gap; rowSpacing: startBox.gap
                Repeater {
                    model: [["Today", startBox.info.today], ["Last 7 days", startBox.info.week], ["All time", startBox.info.total], ["Songs played", startBox.info.plays], ["Day streak", startBox.info.streak]]
                    Panel {
                        Layout.fillHeight: false
                        Label { horizontalAlignment: Text.AlignHCenter; text: modelData[1] === undefined ? "" : modelData[1]; size: 13; fontSizeMode: Text.HorizontalFit; minimumPointSize: 7; font.bold: true }
                        Label { horizontalAlignment: Text.AlignHCenter; text: modelData[0]; size: 8; color: win.t.muted }
                    }
                }
            }

            RowLayout {
                visible: body.ranks; Layout.fillWidth: true; Layout.fillHeight: true; spacing: startBox.gap
                Ranking { title: "Most played"; rows: startBox.info.songs }
                Ranking { title: "Top artists"; rows: startBox.info.artists }
            }
            Item { visible: !body.ranks; Layout.fillHeight: true }

            GridLayout {
                id: shelf
                readonly property int across: Math.max(1, Math.floor((body.width + startBox.gap) / (startBox.u * 13 + startBox.gap)))
                readonly property int down: view.height > startBox.u * 40 ? 2 : 1
                Layout.fillWidth: true; columns: across; uniformCellWidths: true; columnSpacing: startBox.gap; rowSpacing: startBox.gap
                Repeater {
                    model: (startBox.info.shelf || []).slice(0, shelf.across * shelf.down)
                    Panel {
                        id: tile
                        Layout.fillHeight: false
                        RowLayout {
                            Layout.fillWidth: true; spacing: startBox.gap
                            Collage { Layout.preferredWidth: startBox.u * 3; Layout.preferredHeight: startBox.u * 3; radius: 10 * win.round; arts: modelData.arts }
                            ColumnLayout {
                                Layout.fillWidth: true; Layout.minimumWidth: 0; spacing: 0
                                Label { text: modelData.name; size: 10; font.bold: true; color: modelData.open ? win.t.accent : win.t.text }
                                Label { text: modelData.count + (modelData.count === 1 ? " song" : " songs"); size: 8; color: win.t.muted }
                            }
                        }
                        Press { parent: tile; onClicked: { core.playlistOp("open", modelData.name); startBox.close() } }
                    }
                }
            }
        }
    }
}
