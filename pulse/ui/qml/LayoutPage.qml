import QtQuick
import QtQuick.Layouts
import "."

Column { width: parent.width; spacing: 0; visible: prefsBox.cat === 1
    Txt { visible: !prefsBox.slim; text: "Layout & Controls"; pt: 14; font.bold: true }
    Sections {
        rows: true
        Head { text: "Window layout"; topPadding: 16 }
        Head { text: "Controls"; topPadding: 16 }

        PanelOrder {}
        Pick { title: "Toolbar labels"; key: "tool_labels"; tip: "Auto hides labels when tight. Always moves them under icons. Below icons keeps them there. No labels shows icons only."; names: ["Auto", "Always", "Below icons", "No labels"] }

        Dial { title: "Player width"; key: "player_share"; tip: "Split between the player and song list. Or drag the divider."; lo: 0.3; hi: 0.68 }
        Pick { title: "Song actions"; key: "rel_menu"; tip: "Search and Related tracks. Quick: click queues, double-click plays, right-click plays next, hold opens menu. Menu: click opens the menu."; names: ["Quick", "Menu"]; values: ["Gestures", "Dropdown"] }

        Pick { title: "Startup dashboard"; key: "start_panel"; tip: "Show the dashboard when Pulse opens."; names: ["On", "Off"]; values: [true, false] }
        Pick { title: "Open sliders on"; key: "pill_open"; tip: "Hover or click volume and speed to open sliders."; names: ["Hover", "Click"] }

        Pick { visible: win.canShelf; title: "Side panel"; key: "side_panel"; tip: "What fills the extra column on wide windows. Drag any tab out to dock it."; names: ["Playlists", "Up next", "Related", "Lyrics", "Off"] }
        Pick { title: "Jump buttons"; key: "scroll_btns"; tip: "Top and bottom scroll buttons show briefly while scrolling and fade out when idle."; names: ["On", "Off"]; values: [true, false] }

        Dial { visible: win.shelf > 0; title: "Sidebar width"; key: "side_share"; tip: "Width of the side column. Or drag its edge."; lo: 0.16; hi: 0.32 }
        Pick { title: "Layout button"; key: "layout_btn"; tip: "Smart cycles layouts and window modes. Layouts switches panes only. Window modes switches Wide, Compact and Mini."; names: ["Smart", "Layouts", "Window modes"] }
    }
    Item { visible: t.fx_quality !== "Off"; width: 1; height: 6 }
    Rectangle { visible: t.fx_quality !== "Off"; width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Head { visible: t.fx_quality !== "Off"; text: "Motion & transitions"; topPadding: 14 }
    Column { visible: t.fx_quality !== "Off"; width: parent.width; spacing: 0
        Pick { title: "Motion speed"; key: "anim"; tip: "Speed of UI transitions. Off skips most of them."; names: ["Off", "Fast", "Normal", "Relaxed"]; values: [0, 0.65, 1, 1.5] }
        Column { visible: t.anim > 0 && t.thumb !== "Hide"; width: parent.width; spacing: 2
            Pick { title: "Cover transition style"; key: "cover_anim"; tip: "How album art changes between songs."; names: ["Parallax", "Mask", "Transform", "Fade", "Off"] }
            Txt { width: parent.width; wrapMode: Text.Wrap; pt: 8.2; color: t.muted
                text: t.cover_anim === "Parallax" ? "New art slides over the old cover with slight depth."
                    : t.cover_anim === "Mask" ? "Wipes in the next cover without resizing."
                    : t.cover_anim === "Transform" ? "Slight tilt and slide between covers."
                    : t.cover_anim === "Fade" ? "Simple crossfade with a subtle zoom."
                    : "Instant swap, no transition." }
        }
        Pick { title: "View changes instantly"; key: "live_view"; tip: "Fade Settings while dragging a slider so you can preview changes live."; names: ["On", "Off"]; values: [true, false] }
    }
}
