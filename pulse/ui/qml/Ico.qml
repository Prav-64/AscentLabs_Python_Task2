import QtQuick
import QtQuick.Shapes
import "."

Shape {
    id: ico
    property string d; property color c: win.t.text; property bool line: false; property real sz: 24
    width: sz; height: sz; preferredRendererType: Shape.CurveRenderer
    ShapePath { scale: Qt.size(ico.sz / 24, ico.sz / 24); strokeColor: ico.line ? ico.c : "transparent"; strokeWidth: Math.max(2.0, 28.0 / Math.max(12, ico.sz))
        fillColor: ico.line ? "transparent" : ico.c; capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin; PathSvg { path: ico.d } }
}
