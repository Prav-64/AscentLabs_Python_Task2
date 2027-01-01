import QtQuick
import "."

Column { width: parent.width; spacing: 8; visible: prefsBox.cat === 5
    Txt { visible: !prefsBox.slim; text: "Account"; pt: 14; font.bold: true; bottomPadding: 4 }
    Row { spacing: 6
            Txt { text: "YouTube sign-in"; pt: 10; font.bold: true }
            Info { tip: "Only needed for age-restricted songs. The sign-in stays on this PC."; anchors.verticalCenter: parent.verticalCenter } }
    Txt { width: parent.width; wrapMode: Text.Wrap; pt: 9; font.bold: true; color: s.signinProblem ? "#ff6b6b" : s.signedIn ? t.accent : t.muted
        text: s.signinBusy ? "Waiting for the browser" : s.signinProblem ? "⚠ Sign-in problem" : s.signedIn ? "✓ Signed in" : "Not signed in" }
    Txt { width: parent.width; wrapMode: Text.Wrap; pt: 8.2; color: t.muted
        text: s.signinBusy ? "Sign in, then close the browser window."
            : s.signinProblem ? s.signinProblem + " Sign out, then sign in again."
            : s.signedIn ? "Age-restricted songs can play. Saved for next time."
            : "Needed only for age-restricted songs." }
    Flow { width: parent.width; spacing: 8
        Chip { visible: !s.signedIn && !s.signinBusy; label: "Sign in with browser"; bg: t.accent; fg: t.on_accent; onClicked: core.signIn() }
        Chip { visible: !!s.signedIn && !s.signinBusy; label: "Sign out"; onClicked: core.signOut() } } }
