import QtQuick

Item {
    id: root
    property string place: ""
    property int at: -1
    property int rev: -1
    readonly property var row: { root.rev; return at >= 0 ? ui.row(at) : ({}) }
    Pic { id: pic; rev: root.rev; anchors.fill: parent; place: root.place; at: root.at; frozen: sheet.morph < 1 }
    Rectangle { anchors.fill: parent; radius: Theme.tileRadius; color: "transparent"; border { width: 2; color: Theme.c.soft } visible: hover.hovered && root.at !== ui.at }
    Rectangle {
        visible: root.row.starred === true
        anchors { right: parent.right; top: parent.top; margins: 6 } width: 26; height: 26; radius: 13; color: Theme.c.ink; opacity: 0.92
        Icon { anchors.centerIn: parent; size: 16; name: "starred"; tint: Theme.c.gold }
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    TapHandler { onTapped: { ui.select(root.at); sheet.opened(root.at) } }
    Drag_ { key: pic.key; at: root.at; when: true }
    property Item sheet: root.parent && root.parent.parent ? root.parent.parent.parent : null
}
