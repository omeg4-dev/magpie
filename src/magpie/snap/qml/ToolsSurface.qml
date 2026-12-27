import QtQuick
import "../../window/qml" as Kit

// The ground of the bar and of everything that opens from it: one colour, one soft shadow, and no click falls through.
Item {
    id: root
    property int radius: Kit.Theme.cardRadius
    property int lift: 14                       // how far the shadow reaches; the surface is at least 2 * (radius' + lift) high
    // The shadow has the surface's own corner, as far as its height can hold one: eight pieces need radius + lift to be at most half of it.
    Kit.Shadow {
        x: -root.lift; y: -root.lift + 4; width: root.width + 2 * root.lift; height: root.height + 2 * root.lift; spread: root.lift
        radius: Math.max(0, Math.min(root.radius, Math.floor(root.height / 2) - root.lift))
    }
    Rectangle { anchors.fill: parent; radius: root.radius; color: Kit.Theme.c.ink; border.width: 1 / Kit.Theme.dpr; border.color: Kit.Theme.c.edge }
    MouseArea { anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.ArrowCursor; acceptedButtons: Qt.AllButtons; onWheel: (w) => { w.accepted = true } }
}
