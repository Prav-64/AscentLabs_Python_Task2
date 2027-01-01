import QtQuick
import "."

Rectangle {
    id: toast; z: 50
    property string msg: s.needSignin ? s.status + " · click here" : s.status
    property bool up: false
    function scheduleHide() {
        hide.interval = s.needSignin ? 12000 : Math.max(3800, toastMq.over > 0 ? 1800 + toastMq.over * 30 + 1800 : 3800)
        hide.restart()
    }
    onMsgChanged: {
        if (!msg) return
        up = true
        Qt.callLater(scheduleHide)
    }
    readonly property bool onCover: !!win.coverItem && main.showLeft && !win.mini && win.coverItem.width >= 160
    parent: onCover ? win.coverItem.parent : win.contentItem
    readonly property int gap: 16
    readonly property real inset: onCover ? win.coverItem.width * (1 - win.coverItem.scale) / 2 + gap : 0
    x: Math.round(onCover ? win.coverItem.x + (win.coverItem.width - width) / 2 : (parent.width - width) / 2)
    y: Math.round(onCover ? win.coverItem.y + inset : win.mini ? main.y + 5 : win.height - height - win.navHeight - 24)
    property real shown: up && msg !== "" ? 1 : 0
    Behavior on shown { NumberAnimation { duration: (toast.up ? 260 : 280) * win.an; easing.type: toast.up ? Easing.OutCubic : Easing.InOutCubic } }
    opacity: shown
    scale: 0.96 + 0.04 * shown
    transform: Translate { y: (toast.onCover ? -10 : 10) * (1 - toast.shown) }
    readonly property real room: onCover ? win.coverItem.width - 2 * inset : parent.width - (win.mini ? 120 : 24)
    width: Math.ceil(Math.min(Math.max(160, toastMeasure.implicitWidth + 36), room))
    height: Math.ceil(Math.max(34, toastMeasure.implicitHeight + 14)); radius: (height / 2) * win.round; visible: shown > 0.01; color: t.card; border.width: 1; border.color: Qt.alpha(t.accent, 0.35)
    Txt { id: toastMeasure; visible: false; text: toast.msg; pt: 9 }
    Marquee { id: toastMq; anchors.fill: parent; anchors.leftMargin: 16; anchors.rightMargin: 16; text: toast.msg; pt: 9; centered: true }
    Timer { id: hide; interval: 3800; onTriggered: toast.up = false }
    MouseArea { id: toastLink; objectName: "toastLink"; anchors.fill: parent; enabled: !!s.needSignin; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
        onClicked: { prefsBox.cat = 5; prefsBox.open() } }
    Binding { target: win; property: "overToast"; value: toastLink.enabled && toastLink.containsMouse }
}
