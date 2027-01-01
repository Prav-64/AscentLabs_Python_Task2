import QtQuick
import QtQuick.Layouts
import "."

ColumnLayout {
    id: adder
    spacing: 8
    readonly property bool isLink: /^(https?:|www\.|spotify:|list=|(music\.)?youtube\.com\/|youtu\.be\/|open\.spotify\.com\/|soundcloud\.com\/|bandcamp\.com\/)/i.test(field.text.trim())
    function create() { core.playlistOp("new", field.text); field.text = "" }
    function fromLink() {
        core.importLink(field.text)
        if (isLink) field.text = ""
    }
    Field { id: field; Layout.fillWidth: true; Layout.minimumWidth: 0; placeholderText: "Name or playlist link"; onAccepted: adder.isLink ? adder.fromLink() : adder.create() }
    RowLayout {
        spacing: 6
        Chip { Layout.fillWidth: true; label: "New"; bg: win.t.accent; fg: win.t.on_accent; onClicked: adder.create() }
        Chip { Layout.fillWidth: true; label: "From link"; tip: "Import the playlist link typed above"; onClicked: adder.fromLink() }
        Chip { Layout.fillWidth: true; label: "From file"; tip: "Import a .json, .m3u or .txt playlist"; onClicked: pickList.open() }
    }
}
