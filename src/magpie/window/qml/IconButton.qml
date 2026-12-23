import QtQuick

// A quiet control: an icon, and what it does with its key once the pointer rests on it.
Item {
    id: root
    property string icon: ""
    property string hint: ""
    property string key: ""
    property color tint: Theme.c.soft
    property color lit: Theme.c.text
    property bool on: false
    property string side: "top"
    property int size: 20
    signal pressed()
    implicitWidth: 36; implicitHeight: 36
    Rectangle {
        anchors.fill: parent; radius: Theme.boxRadius - 2
        color: press.pressed ? Theme.c.pressed : Theme.c.raised
        opacity: hover.hovered ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
    }
    Icon { anchors.centerIn: parent; name: root.icon; size: root.size; tint: hover.hovered && !root.on ? root.lit : root.tint; scale: press.pressed ? 0.92 : 1 }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor; onHoveredChanged: hovered ? tips.show(root, root.hint, root.key, root.side) : tips.hide(root) }
    TapHandler { id: press; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: { tips.hide(root); root.pressed() } }
}
