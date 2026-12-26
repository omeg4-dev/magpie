import QtQuick
import "../../window/qml" as Kit

// The ground of the bar and of everything that opens from it: one colour, one soft shadow, and no click falls through.
Item {
    id: root
    property int radius: Kit.Theme.cardRadius
    property int lift: 14                       // how far the shadow reaches; the surface is at least 2 * (radius' + lift) high
    Kit.Shadow { x: -root.lift; y: -root.lift + 4; width: root.width + 2 * root.lift; height: root.height + 2 * root.lift; radius: Kit.Theme.tileRadius; spread: root.lift }
    Rectangle { anchors.fill: parent; radius: root.radius; color: Kit.Theme.c.ink; border.width: 1 / Kit.Theme.dpr; border.color: Kit.Theme.clear(Kit.Theme.c.text, 0.1) }
    MouseArea { anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.ArrowCursor; acceptedButtons: Qt.AllButtons; onWheel: (w) => { w.accepted = true } }
}
