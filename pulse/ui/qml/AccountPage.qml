import QtQuick
import QtQuick.Layouts
import "."

Column {
    id: acct; width: parent.width; spacing: 10; visible: prefsBox.cat === 5
    property var info: ({today: "0 min", week: "0 min", total: "0 min", plays: 0, streak: 0, songs: [], artists: []})
    function reload() { info = core.dashboard() }
    Component.onCompleted: reload()
    onVisibleChanged: if (visible) reload()

    Rectangle { width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Item { width: 1; height: 2 }

    RowLayout {
        width: parent.width; spacing: 8
        Txt { text: "Listening stats"; pt: 10; font.bold: true; color: t.accent }
        Item { Layout.fillWidth: true }
        Chip {
            label: "Reset stats"
            tip: "Clear listening time, play counts, streak, and top charts."
            onClicked: win.confirmBox.ask("Reset all listening stats (time, plays, streak and top charts)? This cannot be undone.", () => { core.resetStats(); acct.reload() })
        }
    }

    GridLayout {
        width: parent.width; columns: width < 420 ? 3 : 5; columnSpacing: 8; rowSpacing: 8; uniformCellWidths: true
        Repeater {
            model: [
                ["Today", acct.info.today || "0 min"],
                ["Last 7 days", acct.info.week || "0 min"],
                ["All time", acct.info.total || "0 min"],
                ["Songs played", acct.info.plays || 0],
                ["Day streak", acct.info.streak || 0]
            ]
            Rectangle {
                Layout.fillWidth: true; implicitHeight: statCol.implicitHeight + 16
                radius: 14 * win.round; color: Qt.alpha(t.bg, 0.5); border.width: 1; border.color: Qt.alpha(t.text, 0.07)
                Column {
                    id: statCol; width: parent.width - 12; anchors.centerIn: parent; spacing: 2
                    Txt { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: String(modelData[1]); pt: 12; fontSizeMode: Text.HorizontalFit; minimumPointSize: 7; font.bold: true }
                    Txt { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: modelData[0]; pt: 7.8; color: t.muted }
                }
            }
        }
    }

    component RankCard: Rectangle {
        property string title: ""
        property var rows: []
        width: parent.cell; implicitHeight: rankCol.implicitHeight + 20
        radius: 14 * win.round; color: Qt.alpha(t.bg, 0.5); border.width: 1; border.color: Qt.alpha(t.text, 0.07)
        Column {
            id: rankCol; x: 14; y: 10; width: parent.width - 28; spacing: 4
            Txt { text: title; pt: 9.2; font.bold: true; color: t.accent }
            Txt { visible: !rows.length; width: parent.width; wrapMode: Text.Wrap; pt: 8.2; color: t.muted; text: "Play a few songs and they show up here." }
            Repeater {
                model: rows.slice(0, 5)
                RowLayout {
                    width: parent.width; spacing: 8
                    Txt { Layout.fillWidth: true; Layout.minimumWidth: 0; text: modelData.name; pt: 8.6; elide: Text.ElideRight }
                    Txt { text: modelData.note; pt: 8.2; color: t.muted }
                }
            }
        }
    }

    Sections {
        rows: true; gap: 12
        RankCard { title: "Most played"; rows: acct.info.songs || [] }
        RankCard { title: "Top artists"; rows: acct.info.artists || [] }
    }

    Item { width: 1; height: 2 }
    Rectangle { width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Item { width: 1; height: 2 }
    Txt { text: "Start over"; pt: 10; font.bold: true }
    Txt { width: parent.width; wrapMode: Text.Wrap; pt: 8.4; color: t.muted; text: "Restore puts settings, equalizer and shortcuts back to stock. Reset also erases playlists, lyrics, stats, cache and sign-in." }
    Flow { width: parent.width; spacing: 8
        Chip { label: "Reset everything"; bg: "#c42b1c"; fg: "#ffffff"
            onClicked: win.confirmBox.ask("Erase playlists, lyrics, stats, cache, sign-in and all settings, then restart? This cannot be undone.", () => core.factoryReset()) } }
}
