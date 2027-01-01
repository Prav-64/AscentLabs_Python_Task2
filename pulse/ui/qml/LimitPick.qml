import QtQuick
import QtQuick.Layouts
import "."

Column {
    id: lp
    property string title: ""
    property string tip: ""
    property string name: ""
    property var presets: []
    property int value: 0
    property var format: v => String(v)
    property string example: ""
    property bool editing: false
    property string error: ""
    signal applied

    readonly property bool isCustom: presets.indexOf(value) < 0
    readonly property var labels: presets.map(v => lp.format(v))
    width: parent.width
    spacing: 6

    SettingRow {
        width: parent.width
        title: lp.title
        tip: lp.tip
        note: lp.isCustom ? "Current: " + lp.format(lp.value) + " (custom)" : ""

        Seg {
            Layout.preferredWidth: Math.min(340, Math.max(150, lp.width * 0.48))
            names: lp.labels
            at: lp.presets.indexOf(lp.value)
            onPicked: i => {
                lp.editing = false
                lp.error = ""
                core.setCacheOption(lp.name, lp.presets[i])
                lp.applied()
            }
        }

        Chip {
            label: lp.isCustom && !lp.editing ? lp.format(lp.value) : "Custom"
            bg: lp.editing || lp.isCustom ? win.t.tonal : win.t.field
            fg: lp.editing || lp.isCustom ? win.t.on_tonal : win.t.text
            tip: "Enter a custom value (" + lp.example + ")"
            onClicked: {
                lp.error = ""
                lp.editing = !lp.editing
                if (lp.editing) {
                    customInput.text = lp.value === 0 ? "0" : lp.name === "cache_ahead" ? String(lp.value) : lp.format(lp.value)
                    Qt.callLater(() => customInput.forceActiveFocus())
                }
            }
        }
    }

    RowLayout {
        visible: lp.editing
        width: parent.width
        spacing: 8

        Field {
            id: customInput
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            placeholderText: "Type a limit (" + lp.example + ")"
            onAccepted: applyBtn.clicked()
            Keys.onEscapePressed: { lp.editing = false; lp.error = "" }
        }

        Chip {
            id: applyBtn
            label: "Apply"
            bg: win.t.accent
            fg: win.t.on_accent
            onClicked: {
                const res = core.setCustomCacheLimit(lp.name, customInput.text)
                if (res && res.ok) {
                    lp.editing = false
                    lp.error = ""
                    lp.applied()
                } else {
                    lp.error = (res && res.error) ? res.error : "Invalid limit."
                }
            }
        }

        Chip {
            label: "Cancel"
            onClicked: { lp.editing = false; lp.error = "" }
        }
    }

    Txt {
        visible: lp.editing && lp.error !== ""
        width: parent.width
        wrapMode: Text.Wrap
        pt: 8
        color: "#ff6b6b"
        text: lp.error
    }
}
