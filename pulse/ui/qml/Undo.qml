import QtQuick
import "."

Chip {
    property string key
    visible: String(win.t[key]) !== String(core.defaults[key])
    iconD: "M4 12a8 8 0 1 0 2.3-5.6L4 9M4 4v5h5"; iconSz: 13; tip: "Restore default"
    implicitHeight: 22; implicitWidth: 26
    onClicked: win.confirmBox.ask("Restore this setting to its default?", () => core.restore([key]))
}
