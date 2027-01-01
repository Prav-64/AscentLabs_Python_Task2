import QtQuick
import QtQuick.Layouts
import "."

Column { width: parent.width; spacing: 0; visible: prefsBox.cat === 2
    Txt { visible: !prefsBox.slim; text: "Effects & Graphics"; pt: 14; font.bold: true }
    readonly property bool fxOn: t.fx_quality !== "Off"
    readonly property int halfHz: Math.max(30, Math.round((core.refreshHz || 60) / 2))

    Head { text: "Performance"; topPadding: 10; bottomPadding: 2 }
    Column { width: parent.width; spacing: 0
        Pick { rowH: 40; title: "Effects quality"; key: "fx_quality"; tip: "High runs at " + (core.refreshHz || 60) + " Hz with full blur. Medium runs at " + halfHz + " Hz with lighter blur. Low caps at 30 FPS with full bar detail. Off turns off effects and animations."; names: core.options.fxQualities }
        GraphicsPick { rowH: 40 }
        Pick { rowH: 40; visible: fxOn; title: "Pause effects in background"; key: "bg_pause"; tip: "Stop effects and animations when minimised or covered. Audio keeps playing."; names: ["On", "Off"]; values: [true, false] }
    }

    Item { visible: fxOn; width: 1; height: 6 }
    Rectangle { visible: fxOn; width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Item { visible: fxOn; width: parent.width; height: 40
        Row { spacing: 6; anchors.verticalCenter: parent.verticalCenter
            Txt { text: "Visualizer"; pt: 10; font.bold: true; color: win.t.accent; anchors.verticalCenter: parent.verticalCenter }
            Info { tip: "Shapes over the cover that follow the music. Press " + ((core.keyRows.find(r => r.id === "visualizer") || {keys: "V"}).keys) + " to toggle, hold to cycle styles. " + (core.costs["viz_on"] || ""); anchors.verticalCenter: parent.verticalCenter }
            Undo { key: "viz_on" } }
        Flip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; on: !!t.viz_on; onFlipped: core.setPref("viz_on", !t.viz_on) }
    }
    Sections {
        rows: true; visible: fxOn && !!t.viz_on
        Pick { rowH: 40; title: "Style"; key: "viz_style"; tip: "Bars can drop below the cover on heavy beats. Dots and Mirror stay inside. Ribbon is one wave."; names: core.options.vizStyles }
        Pick { rowH: 40; title: "Response"; key: "viz_flow"; tip: "Calm smooths peaks. Balanced tracks the beat. Punchy reacts fast."; names: ["Calm", "Balanced", "Punchy"]; values: ["Fluid", "Snappy", "Instant"] }

        Pick { rowH: 40; title: "Detail"; key: "viz_count"; tip: "Number of bars, dots, or wave points."; names: ["16", "32", "48", "64"]; values: [16, 32, 48, 64] }
        Dial { rowH: 40; title: "Width"; key: "viz_width"; tip: "How much of the cover width to use."; lo: 0.4; hi: 0.95; full: 0.95 }

        Pick { rowH: 40; title: "Area"; key: "viz_area"; tip: "Full uses the whole cover. Bottom keeps shapes low."; names: ["Full", "Bottom"] }
        Dial { rowH: 40; title: "Height"; key: "viz_gain"; tip: "Max height on loud beats."; lo: 0.1; hi: 1 }

        Pick { rowH: 40; title: "Spacing"; key: "viz_gap"; tip: "Gap between shapes, or wave smoothing for Ribbon."; names: ["Tight", "Normal", "Wide"] }
        Dial { rowH: 40; title: "Opacity"; key: "viz_alpha"; tip: "Lower values let more of the cover show through."; lo: 0.2; hi: 1 }

        Pick { rowH: 40; visible: t.viz_style === "Bars"; title: "Overlap"; key: "viz_overlap"; tip: "Let strong beats drop below the cover over the title and artist."; names: ["On", "Off"]; values: [true, false] }
    }

    Item { visible: fxOn; width: 1; height: 6 }
    Rectangle { visible: fxOn; width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Item { visible: fxOn; width: parent.width; height: 40
        Row { spacing: 6; anchors.verticalCenter: parent.verticalCenter
            Txt { text: "Aura"; pt: 10; font.bold: true; color: win.t.accent; anchors.verticalCenter: parent.verticalCenter }
            Info { tip: "Cover-coloured light around the player. Press " + ((core.keyRows.find(r => r.id === "aura") || {keys: "A"}).keys) + " to toggle, hold to cycle modes. " + (core.costs["aura"] || ""); anchors.verticalCenter: parent.verticalCenter }
            Undo { key: "aura" } }
        Flip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; on: !!t.aura; onFlipped: core.setPref("aura", !t.aura) }
    }
    Sections {
        rows: true; visible: fxOn && !!t.aura
        Pick { rowH: 40; title: "Mode"; key: "aura_mode"; tip: "Cover glows around the art. Glow washes the window. Ambient lights the edges subtly."; names: core.options.auraModes }
        Dial { rowH: 40; title: "Intensity"; key: "aura_gain"; tip: "Brightness and reach of the aura light."; lo: 0.2; hi: 1.5 }

        Pick { rowH: 40; title: "Smoothness"; key: "aura_smooth"; tip: "How gently light follows volume changes. Off reacts right away."; names: ["Off", "Low", "Med", "High"]; values: [0, 0.06, 0.12, 0.2] }
    }
}
