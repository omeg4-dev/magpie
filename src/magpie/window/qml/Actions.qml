import QtQuick

// One thing to press, and the rest within reach.
Row {
    id: root
    readonly property var e: ui.chosen
    property bool wide: false
    spacing: 4
    Rectangle {
        width: root.wide ? 112 : 104; height: 40; radius: Theme.boxRadius
        color: press.pressed ? Theme.c.mark : over.hovered ? Theme.c.accentHover : Theme.c.accent
        Row {
            anchors.centerIn: parent; spacing: 8
            Icon { name: "copy"; size: 18; tint: copy.color; anchors.verticalCenter: parent.verticalCenter }
            Label { id: copy; text: "Copy"; font.weight: Font.DemiBold; color: press.pressed ? Theme.c.onMark : Theme.c.onAccent }
        }
        HoverHandler { id: over; cursorShape: Qt.PointingHandCursor; onHoveredChanged: hovered ? tips.show(parent, "Copy and close", "Enter", "top") : tips.hide(parent) }
        TapHandler { id: press; gesturePolicy: TapHandler.ReleaseWithinBounds; onTapped: ui.do("copy") }
    }
    Item { width: 8; height: 1 }
    IconButton { height: 40; icon: root.e.starred ? "starred" : "star"; tint: root.e.starred ? Theme.c.gold : Theme.c.soft; lit: root.e.starred ? Theme.c.gold : Theme.c.text
                 hint: root.e.starred ? "Remove the star" : "Star"; key: "Ctrl+S"; onPressed: ui.star(-1) }
    IconButton { height: 40; visible: !!root.e.target; icon: "open"; hint: root.e.kind === "link" ? "Open in the browser" : "Open the file"; key: "Ctrl+O"; onPressed: ui.do("open") }
    IconButton { height: 40; visible: root.e.hasFile === true; icon: "folder"; hint: "Show in its folder"; onPressed: ui.do("folder") }
    IconButton { height: 40; visible: root.e.hasFile === true; icon: "path"; hint: "Copy the path"; key: "Ctrl+Shift+C"; onPressed: ui.do("path") }
    IconButton { height: 40; visible: root.e.image === true; icon: "pop"; hint: "Keep it on top in its own window"; onPressed: ui.do("pop") }
    IconButton { height: 40; icon: "trash"; lit: Theme.c.danger; hint: "Delete"; key: "Del"; onPressed: ui.remove() }
}
