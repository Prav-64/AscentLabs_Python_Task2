import QtQuick
import "."

Item {
    id: mq
    property string text; property real pt: 10; property bool bold: false; property color fg: win.t.text; property bool centered: false; property bool alwaysScroll: false
    property real over: Math.max(0, label.implicitWidth - width)
    implicitHeight: label.implicitHeight; clip: true
    property int waiting: 1200
    function resetPos() { label.x = centered && over <= 0 ? Math.round((width - label.implicitWidth) / 2) : 0; waiting = 1200 }
    onTextChanged: resetPos()
    onWidthChanged: resetPos()
    onOverChanged: resetPos()
    property real owed: 0
    function scroll(ms) {
        if (waiting > 0) {
            waiting -= ms
            if (waiting <= 0 && label.x <= -over) { resetPos(); waiting = 6000 }
            return
        }
        label.x = Math.max(-over, label.x - ms / 26)
        if (label.x <= -over) waiting = 1200
        else if (label.x === 0) waiting = 6000
    }
    Connections {
        target: win
        enabled: mq.over > 0 && mq.visible && (s.playing || mq.alwaysScroll)
        function onTick(dt) {
            mq.owed += dt
            if (mq.owed < (win.nogpu ? 0.048 : 0.016)) return
            mq.scroll(mq.owed * 1000)
            mq.owed = 0
        }
    }
    Txt { id: label; height: parent.height; verticalAlignment: Text.AlignVCenter; text: mq.text; pt: mq.pt; font.bold: mq.bold; color: mq.fg; elide: Text.ElideNone
        onImplicitWidthChanged: mq.resetPos() }
}
