import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: artistBox; focus: true; anchors.centerIn: Overlay.overlay; modal: true; padding: 14
    property var names: []
    property string picked: ""
    function show(all) {
        var split = String(all || "").replace(/ - Topic/g, "").split(/\s*(?:,|;|feat\.?|ft\.?)\s+/i).map(x => x.trim()).filter(Boolean)
        names = split.length ? split : [String(all || "").trim()]
        picked = names[0]
        pickField.text = ""
        load()
        open()
    }
    property int replies: 0
    function load() { replies = 0; if (picked) core.openCreator(picked) }
    Connections { target: core; function onCreatorChanged() { artistBox.replies++ } }
    width: Math.min(460, win.width - 24); height: Math.min(560, win.height - win.bar - 28)
    background: Rectangle { radius: 18 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: ColumnLayout {
        spacing: 8
        RowLayout {
            Layout.fillWidth: true; spacing: 8
            Marquee { Layout.fillWidth: true; text: artistBox.picked; pt: 15; bold: true }
            Chip {
                label: "Start radio"
                bg: win.t.accent; fg: win.t.on_accent
                tip: "Play only songs featuring " + artistBox.picked
                onClicked: { core.startArtistRadio(artistBox.picked); artistBox.close() }
            }
        }
        RowLayout {
            Layout.fillWidth: true; spacing: 6
            Field {
                id: pickField
                Layout.fillWidth: true; Layout.minimumWidth: 0
                placeholderText: "Switch artist..."
                onAccepted: {
                    var next = text.trim()
                    if (!next) return
                    if (artistBox.names.indexOf(next) < 0) artistBox.names = artistBox.names.concat([next])
                    artistBox.picked = next
                    text = ""
                    artistBox.load()
                }
            }
            Chip { label: "Go"; onClicked: pickField.accepted() }
        }
        Flow { Layout.fillWidth: true; spacing: 6; visible: artistBox.names.length > 1
            Repeater { model: artistBox.names
                Chip { label: modelData; bg: artistBox.picked === modelData ? win.t.accent : win.t.field
                    fg: artistBox.picked === modelData ? win.t.on_accent : win.t.text
                    onClicked: { artistBox.picked = modelData; artistBox.load() } } } }
        Txt { pt: 8.5; color: win.t.muted
            text: core.creator.length > 0 ? core.creator.length + " songs featuring " + artistBox.picked
                : artistBox.replies > 1 ? "No songs found for " + artistBox.picked + "." : "Loading songs…" }
        List { Layout.fillWidth: true; Layout.fillHeight: true; Layout.rightMargin: -artistBox.rightPadding; gutter: artistBox.rightPadding; model: core.creator
            delegate: Song { id: track; d: modelData; onClicked: { core.act("creator", index); artistBox.close() }
                onAsk: { var p = track.mapToItem(null, track.width / 2, track.height)
                    menu.show([["Play now", "creator", index], ["Play next", "creatornext", index], ["Add to queue", "creatorqueue", index]].concat(menu.about(modelData.title, modelData.artist)), p.x, p.y) } } }
    }
}
