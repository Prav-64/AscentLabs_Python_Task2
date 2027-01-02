import QtQuick
import QtQuick.Layouts
import "."

Column { width: parent.width; spacing: 0; visible: prefsBox.cat === 0
    Txt { visible: !prefsBox.slim; text: "Appearance"; pt: 14; font.bold: true; bottomPadding: 8 }
    Pick { title: "Theme mode"; key: "theme_mode"; tip: "Changes the palette for the window, backdrop, visualizer, and aura."
        names: core.options.themes
        note: t.theme_mode === "Dynamic" ? "Balanced dark colours pulled from the current cover."
            : t.theme_mode === "Expressive" ? "Richer, punchier cover colours across panels and visuals."
            : t.theme_mode === "AMOLED" ? "Pure black background with crisp cover accents."
            : t.theme_mode === "Midnight" ? "Cool deep-slate night look that tames loud covers."
            : t.theme_mode === "Soft" ? "Matte charcoal with gentle pastel cover tones."
            : "Clean greyscale everywhere, including backdrop and visuals." }
    Rectangle { width: parent.width; height: 1; color: Qt.alpha(t.text, 0.08) }
    Sections {
        rows: true
        Head { text: "Colors & backdrop"; topPadding: 14 }
        Head { text: "Typography, shape & icon"; topPadding: 14 }

        Column { id: accent; spacing: 6
            property bool open: false
            Item { width: parent.width; height: 46
                RowLayout { anchors.fill: parent; spacing: 8
                    Txt { text: "Accent colour"; pt: 10; color: win.t.text; Layout.alignment: Qt.AlignVCenter }
                    Item { Layout.fillWidth: true }
                    Rectangle { Layout.preferredWidth: 30; Layout.preferredHeight: 30; radius: 15 * win.round; color: t.accent; border.width: accent.open ? 2 : 0; border.color: t.text
                        Press { onClicked: accent.open = !accent.open } }
                    Field { Layout.preferredWidth: 94; implicitHeight: 32; placeholderText: "#rrggbb"; text: t.color
                        onAccepted: if (/^#[0-9a-fA-F]{6}$/.test(text)) core.setPref("color", text) }
                    Chip { implicitHeight: 32; label: "Auto"; bg: t.color ? t.field : t.accent; fg: t.color ? t.text : t.on_accent; tip: "Match the accent colour to the current cover."; onClicked: core.setPref("color", "") }
                }
            }
            Rectangle { width: parent.width; height: accent.open ? 90 : 0; visible: height > 1; clip: true; Behavior on height { NumberAnimation { duration: 150 * win.an } }
                radius: 14 * win.round
                gradient: Gradient { orientation: Gradient.Horizontal
                    GradientStop { position: 0; color: "#ff0000" } GradientStop { position: 0.17; color: "#ffff00" } GradientStop { position: 0.33; color: "#00ff00" }
                    GradientStop { position: 0.5; color: "#00ffff" } GradientStop { position: 0.67; color: "#0000ff" } GradientStop { position: 0.83; color: "#ff00ff" } GradientStop { position: 1; color: "#ff0000" } }
                Rectangle { anchors.fill: parent; radius: 14 * win.round; gradient: Gradient { GradientStop { position: 0; color: "#00ffffff" } GradientStop { position: 1; color: "#ffffff" } } }
                MouseArea { anchors.fill: parent; preventStealing: true; cursorShape: Qt.CrossCursor
                    function choose(m) { core.slide("color", Qt.hsva(Math.max(0, Math.min(0.999, m.x / width)), Math.max(0, Math.min(1, 1 - m.y / height)), 1, 1).toString()) }
                    onPressed: m => choose(m); onPositionChanged: m => choose(m) }
            }
        }
        Item { id: fontRow; height: narrow ? 68 : 46
            readonly property bool narrow: width < 320
            readonly property bool flashed: prefsBox.flashKey === "font_family"
            Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
                color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
                opacity: fontRow.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
            Txt { text: "Font family"; pt: 10; color: win.t.text; y: parent.narrow ? 4 : Math.round((parent.height - height) / 2) }
            Drop { width: parent.narrow ? parent.width : Math.min(220, parent.width * 0.56); anchors.right: parent.right; y: parent.narrow ? 28 : Math.round((parent.height - height) / 2); model: core.fonts(); currentIndex: model.indexOf(t.font_family); onActivated: core.setPref("font_family", currentText) }
        }

        Dial { visible: t.theme_mode !== "Mono"; title: "Colour strength"; key: "vividness"; tip: "How strongly cover colours tint the app." }
        Item { visible: t.theme_mode === "Mono"; height: 46 }
        Pick { title: "Text scale"; key: "font_scale"; tip: "Size of text across the app."; names: ["S", "M", "L", "XL"] }

        Pick { title: "Surface"; key: "surface"; tip: "Solid is opaque and lightest. Frosted tints over the backdrop. Glass shows more through panels."; names: ["Solid", "Frosted", "Glass"] }
        Pick { title: "Button size"; key: "btn_size"; tip: "Size of playback buttons below the cover."; names: ["S", "M", "L"] }

        Pick { title: "Thumbnail"; key: "thumb"; tip: "Show sharp art, blur it, or hide covers."; names: ["Show", "Blur", "Hide"] }
        Pick { title: "List density"; key: "density"; tip: "Compact fits more songs. Cosy gives rows more room."; names: ["Compact", "Cosy"] }

        Pick { visible: t.surface !== "Solid"; title: "Cover backdrop"; key: "coverbg"; tip: "Blurred cover art behind the window."; names: ["On", "Off"]; values: [true, false] }
        Item { visible: t.surface === "Solid"; height: 46 }
        Dial { title: "Corner curvature"; key: "radius"; tip: "Roundness of cards, dialogs, and buttons."; lo: 5; hi: 25 }

        Dial { visible: t.surface !== "Solid" && !!t.coverbg; title: "Backdrop blur"; key: "blur"; tip: "How soft the background cover looks." }
        Item { visible: t.surface === "Solid" || !t.coverbg; height: 46 }
        Pick { title: "App icon"; key: "icon"; tip: "Icon used in the title bar and taskbar."; names: ["Note", "Disc", "Pulse"]; values: ["Note", "Disc", "Wave"] }

        Item { width: 1; height: 46 }
        Item { height: 46
            id: customIconRow
            readonly property bool flashed: prefsBox.flashKey === "icon_path"
            Rectangle { anchors.fill: parent; anchors.leftMargin: -8; anchors.rightMargin: -8; radius: 12 * win.round
                color: Qt.alpha(win.t.accent, 0.14); border.width: 1; border.color: Qt.alpha(win.t.accent, 0.45)
                opacity: customIconRow.flashed ? 1 : 0; Behavior on opacity { NumberAnimation { duration: 240 } } }
            Row { spacing: 6; height: 22; anchors.verticalCenter: parent.verticalCenter
                Txt { text: "Custom icon"; pt: 10; color: win.t.text; anchors.verticalCenter: parent.verticalCenter }
                Undo { key: "icon_path" } }
            Chip { anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter; implicitHeight: 32; label: "Choose image…"; tip: "Pick a PNG, ICO, JPG, or SVG as the app icon."; onClicked: pickIcon.open() }
        }
    }
}
