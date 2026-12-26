import QtQuick
import "../../window/qml" as Kit

// The small dark pill for a size, a position or a colour. Put it on a whole screen pixel, or its letters go soft.
Item {
    id: root
    property alias text: line.text
    property real dpr: 1
    width: Math.ceil((line.implicitWidth + 20) * dpr) / dpr
    height: Math.ceil(24 * dpr) / dpr

    Kit.Shadow { x: -8; y: -5; width: root.width + 16; height: root.height + 16; radius: 4; spread: 8 }
    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: Kit.Theme.clear(Kit.Theme.c.ink, 0.94)
        border { width: 1; color: Kit.Theme.c.edge }
        antialiasing: true
    }
    Kit.Label {
        id: line
        code: true
        font.pixelSize: 12
        elide: Text.ElideNone
        x: Math.round((root.width - implicitWidth) / 2 * root.dpr) / root.dpr
        y: Math.round((root.height - implicitHeight) / 2 * root.dpr) / root.dpr
    }
}
