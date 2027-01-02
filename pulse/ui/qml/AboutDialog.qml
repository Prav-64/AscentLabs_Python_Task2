import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Popup {
    id: aboutBox; focus: true; modal: true; anchors.centerIn: Overlay.overlay; padding: 16
    width: Math.min(440, win.width - 16); height: Math.min(500, win.height - 16)
    background: Rectangle { radius: 19 * win.round; color: win.t.card; border.width: 1; border.color: Qt.alpha(win.t.text, 0.1) }
    contentItem: ColumnLayout {
        Flickable { id: aboutView; ScrollBar.vertical: Rail {} Nav { view: aboutView } Layout.fillWidth: true; Layout.fillHeight: true; clip: true; contentHeight: legal.height; boundsBehavior: Flickable.StopAtBounds
            Column { id: legal; width: parent.width - 10; spacing: 8
                Image { anchors.horizontalCenter: parent.horizontalCenter; width: 60; height: 60; source: win.logo; sourceSize: Qt.size(256, 256); mipmap: true }
                Txt { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Pulse Player"; pt: 17; font.bold: true }
                Txt { width: parent.width; horizontalAlignment: Text.AlignHCenter; text: "Version 1.0  •  Made by Prav64"; pt: 9; color: win.t.muted }
                Item { width: 1; height: 4 }
                AboutCard { title: "Just so you know"; body: "Personal project — not tied to or endorsed by YouTube, Google, SoundCloud, Apple, or LRCLIB. Streaming or saving audio through unofficial tools can go against a service’s terms or local copyright rules, so only save stuff you have the right to. Songs, covers, and lyrics belong to their owners." }
                AboutCard { title: "Signing in"; body: "Connecting a YouTube account to a third-party app can get it flagged. If you need age-restricted songs, a spare account is safer." }
                AboutCard { title: "No warranty"; body: "Provided as is — use it at your own risk." }
                AboutCard { title: "Open-source software"; body: "Qt / PySide6 (LGPLv3, GPL or commercial)\nyt-dlp (Unlicense)\nytmusicapi (MIT)\nimageio-ffmpeg (BSD-2; its FFmpeg build has its own GPL/LGPL terms)\npylibrb and Rubber Band (GPL)\nPillow (MIT-CMU)\nNumPy (BSD-3)\nsounddevice (MIT)\nkeyring (MIT)" }
                AboutCard { title: "Services"; body: "Lyrics from YouTube Music, LRCLIB, YouTube captions and lyrics.ovh. Explicit tags checked with YouTube Music and iTunes Search." }
            } }
        Chip { Layout.fillWidth: true; label: "Close"; onClicked: aboutBox.close() } }
}
