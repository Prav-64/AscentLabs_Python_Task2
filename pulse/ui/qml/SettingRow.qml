import QtQuick
import QtQuick.Layouts
import "."

RowLayout {
    id: row
    property string title: ""
    property string tip: ""
    property string note: ""
    property string key: ""
    default property alias control: slot.data

    width: parent.width
    spacing: 14

    Column {
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        Layout.alignment: Qt.AlignVCenter
        spacing: 2

        Row {
            spacing: 6
            Txt { text: row.title; pt: 9.6; font.bold: true; anchors.verticalCenter: parent.verticalCenter }
            Info { visible: row.tip !== ""; tip: row.tip; anchors.verticalCenter: parent.verticalCenter }
            Undo { visible: row.key !== ""; key: row.key; anchors.verticalCenter: parent.verticalCenter }
        }

        Txt {
            visible: row.note !== ""
            width: parent.width
            wrapMode: Text.Wrap
            text: row.note
            pt: 8
            color: win.t.muted
        }
    }

    RowLayout {
        id: slot
        Layout.alignment: Qt.AlignVCenter
        spacing: 8
    }
}
