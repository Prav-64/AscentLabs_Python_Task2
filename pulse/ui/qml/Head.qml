import QtQuick
import "."

Txt { width: parent && parent.cell ? parent.cell : parent ? parent.width : implicitWidth; pt: 9.2; font.bold: true; color: win.t.accent; topPadding: 14; bottomPadding: 4 }
