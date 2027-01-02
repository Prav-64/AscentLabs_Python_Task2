import QtQuick
import QtQuick.Layouts
import "."

Column { width: parent.width; spacing: 0; visible: prefsBox.cat === 1
    Txt { visible: !prefsBox.slim; text: "Layout & Controls"; pt: 14; font.bold: true }
    Sections {
        rows: true; rowGap: 6
        Head { text: "Window layout"; topPadding: 16 }
        Head { text: "Controls"; topPadding: 16 }

        PanelOrder {}
        Pick { title: "Toolbar labels"; key: "tool_labels"; tip: "Auto hides labels when space gets tight. Always keeps them visible (moves under icons if narrow)."; names: ["Auto", "Always", "Below icons", "No labels"] }

        Dial { title: "Player width"; key: "player_share"; tip: "Split between player and song list. You can also drag the gap between them."; lo: 0.3; hi: 0.68 }
        Pick { title: "Song actions"; key: "rel_menu"; tip: "Quick: click queues, double-click plays, right-click plays next, hold opens the menu. Menu: click opens the menu."; names: ["Quick", "Menu"]; values: ["Gestures", "Dropdown"] }

        Pick { title: "Startup dashboard"; key: "start_panel"; tip: "Open on the dashboard instead of jumping straight into the player."; names: ["On", "Off"]; values: [true, false] }
        Pick { title: "Open sliders on"; key: "pill_open"; tip: "Show the volume and speed sliders on hover or only after a click."; names: ["Hover", "Click"] }

        Pick { visible: win.canShelf; title: "Side panel"; key: "side_panel"; tip: "Extra column on wide windows. Drag any tab out to dock it."; names: ["Playlists", "Up next", "Related", "Lyrics", "Off"] }
        Pick { title: "Jump buttons"; key: "scroll_btns"; tip: "Top and bottom scroll buttons pop up when you scroll and fade out when idle."; names: ["On", "Off"]; values: [true, false] }

        Dial { visible: win.shelf > 0; title: "Sidebar width"; key: "side_share"; tip: "Width of the side column. You can also drag its edge."; lo: 0.16; hi: 0.32 }
        Pick { title: "Layout button"; key: "layout_btn"; tip: "Smart flips layouts and window sizes. Layouts only swaps panes. Window modes switches Wide, Compact, and Mini."; names: ["Smart", "Layouts", "Window modes"] }
    }
    Item { visible: t.fx_quality !== "Off"; width: 1; height: 10 }
    Rectangle { visible: t.fx_quality !== "Off"; width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Head { visible: t.fx_quality !== "Off"; text: "Motion & transitions"; topPadding: 14; bottomPadding: 4 }
    Column { visible: t.fx_quality !== "Off"; width: parent.width; spacing: 6
        Pick { title: "Motion speed"; key: "anim"; tip: "How fast UI transitions run. Off snaps right there."; names: ["Off", "Fast", "Normal", "Relaxed"]; values: [0, 0.65, 1, 1.5] }
        Pick { visible: t.anim > 0 && t.thumb !== "Hide"; title: "Cover transition"; key: "cover_anim"; tip: "How the cover swaps when the track changes."
            names: ["Parallax", "Mask", "Transform", "Fade", "Off"]
            note: t.cover_anim === "Parallax" ? "New cover slides over the old one with a slight depth shift."
                : t.cover_anim === "Mask" ? "Wipes the next cover in without resizing it."
                : t.cover_anim === "Transform" ? "Subtle tilt and slide between covers."
                : t.cover_anim === "Fade" ? "Smooth crossfade with a light zoom."
                : "Instant swap, no animation." }
        Pick { title: "Preview while dragging"; key: "live_view"; tip: "Fades Settings out while you drag a slider so you can see changes underneath."; names: ["On", "Off"]; values: [true, false] }
    }
}
