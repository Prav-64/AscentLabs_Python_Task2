import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

ColumnLayout {
    id: view
    property int pad: 12
    property bool finding: false
    property string findText: ""
    readonly property string query: encodeURIComponent((s.title + " " + s.artist).trim())
    readonly property string findLow: findText.trim().toLowerCase()
    function jumpMatch(step) {
        if (!findLow) return
        var list = core.lines || []
        if (!list.length) return
        var start = words.currentIndex >= 0 ? words.currentIndex : 0
        for (var i = 1; i <= list.length; i++) {
            var idx = (start + step * i + list.length) % list.length
            if (String(list[idx]).toLowerCase().indexOf(findLow) >= 0) {
                words.positionViewAtIndex(idx, ListView.Center)
                words.currentIndex = idx
                return
            }
        }
    }
    RowLayout {
        visible: view.finding
        Layout.fillWidth: true; Layout.leftMargin: 8; Layout.rightMargin: 4; Layout.topMargin: 4; spacing: 6
        Field {
            id: lineFind
            Layout.fillWidth: true; Layout.minimumWidth: 0
            placeholderText: "Jump to a line..."
            onTextChanged: { view.findText = text; view.jumpMatch(1) }
            onAccepted: view.jumpMatch(1)
            Keys.onEscapePressed: { text = ""; view.finding = false; focus = false }
        }
        Chip { label: "Prev"; onClicked: view.jumpMatch(-1) }
        Chip { label: "Next"; onClicked: view.jumpMatch(1) }
        Chip { label: "✕"; onClicked: { lineFind.text = ""; view.finding = false } }
    }
    List {
        id: words
        muted: win.covered
        property bool browsing: false
        function follow() {
            browsing = false
            if (!t.lyric_follow || !t.lyric_autoscroll) { return }
            if (s.line >= 0) positionViewAtIndex(s.line, ListView.Center)
            else positionViewAtBeginning()
        }
        onModelChanged: { browsing = false; if (t.lyric_follow && t.lyric_autoscroll) Qt.callLater(follow) }
        onVisibleChanged: if (visible && t.lyric_follow && t.lyric_autoscroll && !browsing) Qt.callLater(follow)
        onUserScrolled: { browsing = true; back.restart() }
        Timer { id: back; interval: 4500; onTriggered: if (words.moving) restart(); else if (t.lyric_follow && t.lyric_autoscroll) words.follow(); else words.browsing = false }
        Layout.fillHeight: true; Layout.fillWidth: true; Layout.topMargin: 6; Layout.rightMargin: -view.pad; gutter: view.pad; model: core.lines; spacing: 10
        currentIndex: t.lyric_follow && !s.isInstrumental ? s.line : -1
        highlightMoveDuration: 300; preferredHighlightBegin: height * 0.3; preferredHighlightEnd: height * 0.5
        highlightRangeMode: t.lyric_follow && t.lyric_autoscroll && !words.browsing && !s.isInstrumental ? ListView.ApplyRange : ListView.NoHighlightRange
        delegate: Txt {
            readonly property bool cur: !!t.lyric_follow && !s.isInstrumental && index === s.line
            readonly property bool hit: !!view.findLow && String(modelData).toLowerCase().indexOf(view.findLow) >= 0
            width: ListView.view.width - ListView.view.gutter; leftPadding: 8; rightPadding: 44
            text: modelData; wrapMode: Text.Wrap; pt: cur ? 12.5 : 11.5; font.bold: cur || hit
            color: s.isInstrumental ? t.muted : cur ? t.accent : hit ? t.on_tonal : !t.lyric_follow ? t.text : index < s.line ? t.dim : t.muted
            Press { onClicked: if (t.lyric_follow && !s.isInstrumental) core.act("line", index) }
        }
    }
    RowLayout {
        Layout.fillWidth: true; Layout.leftMargin: 4; Layout.rightMargin: 2; spacing: 6
        Chip {
            id: srcChip
            readonly property var keys: core.options.lyricKeys
            readonly property var labels: core.options.lyricShort
            readonly property var names: core.options.lyricNames
            readonly property bool isLocal: t.lyric_src === "Auto" && String(s.lyricSrcLabel || "").toLowerCase().indexOf("local") >= 0
            readonly property var empty: s.emptySources || []
            readonly property var avail: {
                var list = keys.filter(k => k === "Auto" || empty.indexOf(k) < 0)
                return list.length ? list : ["Auto"]
            }
            readonly property int at: Math.max(0, keys.indexOf(t.lyric_src))
            visible: !!s.hasLyrics || !!s.isInstrumental || t.lyric_src !== "Auto" || avail.length > 1
            implicitHeight: 32
            label: isLocal ? "Pasted" : labels[at]
            iconD: "M20 12a8 8 0 1 1-2.3-5.6M20 3v5h-5"
            iconAfter: true
            iconSz: 14
            tip: "Source: " + (isLocal ? "Pasted" : names[at]) + ". Click to switch."
            onClicked: {
                var pos = avail.indexOf(t.lyric_src)
                var next = avail[(pos + 1) % avail.length]
                core.setPref("lyric_src", next)
            }
        }
        Chip {
            visible: !!s.hasLyrics && !s.isInstrumental
            implicitHeight: 32
            label: "Follow"
            bg: t.lyric_follow ? t.tonal : t.field
            fg: t.lyric_follow ? t.on_tonal : t.muted
            tip: t.lyric_follow ? "Turn off lyric highlight and follow." : "Highlight lines along with the song."
            onClicked: core.setPref("lyric_follow", !t.lyric_follow)
        }
        Chip {
            readonly property bool busy: !!s.lyricSyncBusy
            readonly property bool active: !!s.lyricAiOn
            visible: !!s.hasLyrics && !s.isInstrumental && !!t.lyric_follow
            implicitHeight: 32
            label: busy ? "AI syncing…" : "AI sync"
            bg: busy || active ? t.tonal : t.field
            fg: busy || active ? t.on_tonal : t.muted
            tip: busy ? "Aligning lyrics to audio…"
                : active ? "AI sync is active for this song only. Click to use source timing."
                : "Align lyrics to audio with AI (for this song only)."
            onClicked: core.syncLyrics()
        }
        Chip {
            visible: !!s.hasLyrics && !s.isInstrumental && !!t.lyric_follow && words.browsing && s.line >= 0
            implicitHeight: 32
            label: "Live"
            bg: t.field; fg: t.accent
            tip: "Scroll back to the current lyric line."
            onClicked: { back.stop(); words.browsing = false; if (s.line >= 0) words.positionViewAtIndex(s.line, ListView.Center) }
        }
        Item { Layout.fillWidth: true }
        IconBtn {
            visible: !!s.hasLyrics && !s.isInstrumental
            implicitWidth: 32; implicitHeight: 32; sz: 18; line: true
            d: "M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14zM20 20l-4.2-4.2"
            color: view.finding ? t.tonal : "transparent"
            tip: "Find in lyrics"
            onClicked: {
                view.finding = !view.finding
                if (view.finding) Qt.callLater(() => lineFind.forceActiveFocus())
                else lineFind.text = ""
            }
        }
        IconBtn {
            id: moreBtn
            objectName: "lyricsMoreBtn"
            implicitWidth: 32; implicitHeight: 32; sz: 18; line: true
            d: "M12 6h.01M12 12h.01M12 18h.01"
            tip: "More lyrics options"
            onClicked: {
                var p = moreBtn.mapToItem(null, moreBtn.width, 0)
                var items = [
                    ["Find best lyrics (Auto)", "lyrics:auto"],
                    [t.lyric_follow ? "Turn off lyric follow" : "Turn on lyric follow", "lyrics:follow"],
                ]
                if (t.lyric_follow && !s.isInstrumental) {
                    items.push([t.lyric_autoscroll ? "Turn off auto-scroll" : "Turn on auto-scroll", "lyrics:autoscroll"])
                    items.push([s.lyricAiOn ? "Turn off AI sync (this song)" : "Sync with AI (this song)", "lyrics:sync"])
                }
                items.push(
                    ["Re-fetch current source", "lyrics:refetch"],
                    ["Paste lyrics", "lyrics:paste"],
                )
                if (srcChip.isLocal) items.push(["Remove pasted lyrics", "lyrics:clearpaste"])
                items.push(
                    ["Search LRCLIB", "url", "https://lrclib.net/search?q=" + view.query],
                    ["Search Genius", "url", "https://genius.com/search?q=" + view.query],
                    ["Search AZLyrics", "url", "https://search.azlyrics.com/search.php?q=" + view.query],
                    ["Search Musixmatch", "url", "https://www.musixmatch.com/search/" + view.query],
                    ["Search Google", "url", "https://www.google.com/search?q=" + view.query + "+lyrics"],
                )
                var estH = items.length * 36 + 16
                menu.show(items, p.x - 220, p.y - estH)
            }
        }
    }
}
