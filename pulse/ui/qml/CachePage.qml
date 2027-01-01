import QtQuick
import QtQuick.Layouts
import "."

Column {
    id: sto
    width: parent.width
    spacing: 12
    visible: prefsBox.cat === 4
    property var u: ({})
    property bool sure: false
    property bool details: false

    Timer {
        interval: 5000
        repeat: true
        triggeredOnStart: true
        running: prefsBox.visible && prefsBox.cat === 4
        onTriggered: sto.u = core.usage()
    }

    Txt { visible: !prefsBox.slim; text: "Cache"; pt: 14; font.bold: true; bottomPadding: 2 }

    function clearCache() {
        if (sure) { core.act("clear"); u = core.usage() }
        sure = !sure
    }

    function sizeText(mb) {
        if (mb === 0) return "No limit"
        return mb >= 1024 ? Number((mb / 1024).toFixed(2)) + " GB" : mb + " MB"
    }

    GridLayout {
        width: parent.width
        columns: width < 420 ? 2 : 3
        uniformCellWidths: true
        columnSpacing: 16
        rowSpacing: 12

        Repeater {
            model: [
                ["App memory", sto.u.ram || "…", ""],
                ["Free memory", sto.u.freeMemory || "…", sto.u.totalMemory || ""],
                ["Network", sto.u.netRate || "Idle", ""],
                ["Cached on disk", sto.u.total || "…", ""],
                ["Free disk space", sto.u.freeDisk || "…", sto.u.totalDisk || ""],
                ["Downloaded", sto.u.netTotal || "0 B", "this session"]
            ]

            Column {
                Layout.fillWidth: true
                spacing: 2
                Txt {
                    text: modelData[1]
                    pt: 13.5
                    font.bold: true
                    color: modelData[0] === "Network" && modelData[1] !== "Idle" ? t.accent : t.text
                }
                Txt {
                    width: parent.width
                    text: modelData[2] ? modelData[0] + " " + modelData[2] : modelData[0]
                    pt: 8
                    color: t.muted
                }
            }
        }
    }

    Column {
        width: parent.width
        spacing: 6
        Rectangle {
            width: parent.width
            height: 6
            radius: 3 * win.round
            color: t.line
            clip: true
            Row {
                anchors.fill: parent
                Rectangle { width: parent.width * (sto.u.share || 0); height: 6; color: t.accent }
                Rectangle { width: parent.width * (sto.u.coverShare || 0); height: 6; color: t.tonal_hi }
            }
        }
        Txt {
            width: parent.width
            wrapMode: Text.Wrap
            pt: 8.2
            color: t.muted
            text: (sto.u.songs || 0) + " songs on disk (" + (sto.u.audio || "0 B") + ")  •  "
                + (sto.u.memSongs || 0) + " in memory (" + (sto.u.memAudio || "0 B") + ")  •  Artwork "
                + (sto.u.covers || "0 B") + "  •  Other " + (sto.u.extra || "0 B")
        }
    }

    Rectangle { width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }

    Column {
        width: parent.width
        spacing: 14

        SettingRow {
            title: "Precaching"
            tip: "Download upcoming songs before they play."
            note: "Get the next songs ready before they play."
            Flip { on: !!s.precacheOn; onFlipped: { core.setCacheOption("precache_on", s.precacheOn ? 0 : 1); sto.u = core.usage() } }
        }

        SettingRow {
            visible: !!s.precacheOn
            title: "Caching mode"
            tip: "Data Saver caches the next song. Aggressive fills up to your limit. Custom picks how many ahead."
            note: sto.u.precache || ""
            Seg {
                Layout.preferredWidth: Math.min(300, Math.max(150, sto.width * 0.48))
                names: core.options.cacheLevels
                at: names.indexOf(s.cache)
                onPicked: i => { core.setCache(names[i]); sto.u = core.usage() }
            }
        }

        LimitPick {
            visible: !!s.precacheOn && s.cache === "Custom"
            title: "Songs ahead"
            tip: "How many upcoming songs to prepare."
            name: "cache_ahead"
            presets: core.options.cacheAhead
            value: s.cacheAhead || 1
            format: n => String(n)
            example: "1 to 50 songs"
            onApplied: sto.u = core.usage()
        }

        SettingRow {
            title: "Save cache to disk"
            tip: "Keep cached songs across restarts. Off keeps them in memory only."
            note: s.cacheDisk ? "Kept on this computer." : "Kept in memory until you close the app."
            Flip { on: !!s.cacheDisk; onFlipped: { core.setCacheOption("cache_disk", s.cacheDisk ? 0 : 1); sto.u = core.usage() } }
        }

        LimitPick {
            visible: !s.cacheDisk
            title: "Memory limit"
            tip: "Most memory used for cached songs. Oldest go first."
            name: "cache_ram_mb"
            presets: core.options.cacheRam
            value: s.cacheRam || 0
            format: sto.sizeText
            example: "64 MB to 16 GB"
            onApplied: sto.u = core.usage()
        }

        LimitPick {
            visible: !!s.cacheDisk
            title: "Disk limit"
            tip: "Most disk space used for cached songs. Oldest go first."
            name: "cache_disk_mb"
            presets: core.options.cacheDisk
            value: s.cacheDiskMb === undefined ? 1024 : s.cacheDiskMb
            format: sto.sizeText
            example: "64 MB to 1 TB, or 0"
            onApplied: sto.u = core.usage()
        }

        SettingRow {
            visible: !!s.cacheDisk
            title: "Clear cache on exit"
            tip: "Delete cached songs on close. Playlists and settings stay."
            note: "Start fresh next time."
            Flip { on: !!s.onexit; onFlipped: core.act("onexit") }
        }

        SettingRow {
            visible: !!s.cacheDisk
            title: "Cache location"
            note: t.cache_dir ? t.cache_dir + "/PulseCache" : core.cacheFolder
            Undo { key: "cache_dir" }
            Chip { label: "Choose folder…"; tip: "Move the cache folder. Restart to apply."; onClicked: pickCache.open() }
            Chip {
                visible: core.cacheFolder.indexOf("PulseCache") >= 0 ? !t.cache_dir : !!t.cache_dir
                label: "Restart"
                tip: "Restart to use the new cache folder."
                bg: t.accent
                fg: t.on_accent
                onClicked: core.act("restart")
            }
        }
    }

    RowLayout {
        width: parent.width
        spacing: 8
        Chip {
            label: sto.details ? "Hide stats for nerds" : "Stats for nerds"
            bg: sto.details ? t.tonal : t.field
            fg: sto.details ? t.on_tonal : t.text
            tip: "Show codec, buffer, DSP, and runtime details."
            onClicked: sto.details = !sto.details
        }
        Item { Layout.fillWidth: true }
    }

    Rectangle {
        visible: sto.details
        width: parent.width
        height: nerdCol.implicitHeight + 24
        radius: 14 * win.round
        color: Qt.alpha(t.bg, 0.55)
        border.width: 1
        border.color: Qt.alpha(t.text, 0.08)
        Column {
            id: nerdCol
            x: 16
            y: 12
            width: parent.width - 32
            spacing: 8
            Txt { text: "Playback details"; pt: 9.2; font.bold: true; color: t.accent }
            GridLayout {
                width: parent.width
                columns: width >= 540 ? 2 : 1
                columnSpacing: 24
                rowSpacing: 6
                uniformCellWidths: true
                Repeater {
                    model: [
                        ["Source", sto.u.source || "Idle"],
                        ["Buffer", sto.u.pcmBuf || "0.0s"],
                        ["Format", sto.u.codec || "—"],
                        ["DSP", sto.u.dsp || "—"],
                        ["Protocol", sto.u.protocol || "—"],
                        ["Latency", (sto.u.resolveMs || "—") + "  •  " + (sto.u.activeDl || 0) + " DL  •  " + (sto.u.warmLinks || 0) + " warm"],
                        ["Video ID", sto.u.videoId || "—"],
                        ["Runtime", sto.u.runtime || "—"]
                    ]
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: 10
                        Txt { Layout.preferredWidth: 64; text: modelData[0]; pt: 8; color: t.dim }
                        Txt { Layout.fillWidth: true; text: modelData[1]; wrapMode: Text.Wrap; Layout.minimumWidth: 0; pt: 8; color: t.text; font.family: core.monoFont }
                    }
                }
            }
        }
    }
}
