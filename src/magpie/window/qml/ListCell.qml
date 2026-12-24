import QtQuick

Item {
    id: root
    property string place: ""
    property int at: -1
    property int rev: -1
    readonly property var row: { root.rev; return at >= 0 ? ui.row(at) : ({}) }
    readonly property bool chosen: at === ui.at
    Rectangle { anchors.fill: parent; radius: Theme.boxRadius; color: Theme.c.hover; visible: hover.hovered && !root.chosen }
    Item {
        x: 8; width: 60; height: parent.height
        Icon { visible: root.row.kind !== "image"; anchors.centerIn: parent; name: root.row.icon || ""; tint: root.chosen ? Theme.c.accent : Theme.c.soft }
        Pic { id: pic; rev: root.rev; visible: root.row.kind === "image"; y: 8; width: 60; height: 44; radius: 6; place: root.place; at: root.row.kind === "image" ? root.at : -1 }
    }
    Column {
        x: 80; width: root.width - x - (root.row.kind === "link" ? Math.ceil(time.width) + 30 : 112) - (root.row.starred ? 22 : 0); anchors.verticalCenter: parent.verticalCenter; spacing: 2
        Label {
            width: parent.width; text: root.row.title || ""; code: root.row.mono === true
            textFormat: root.row.html ? Text.RichText : Text.PlainText
            readonly property bool link: root.row.kind === "link"
            wrapMode: link ? Text.WrapAnywhere : root.row.kind === "sentence" ? Text.Wrap : Text.NoWrap; maximumLineCount: link || root.row.kind === "sentence" ? 2 : 1
        }
        Label {
            width: parent.width; visible: text !== ""; text: root.row.sub || ""; code: root.row.subMono === true; font.pixelSize: Theme.small; color: Theme.c.soft
            textFormat: root.row.subHtml ? Text.RichText : Text.PlainText; wrapMode: Text.NoWrap
        }
    }
    Label { anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } text: root.row.time || ""; font.pixelSize: Theme.small; color: Theme.c.soft; id: time; visible: root.row.starred === true || !star.shown }
    HoverHandler { id: hover }
    TapHandler { onTapped: ui.select(root.at); onDoubleTapped: ui.do("copy") }
    IconButton {
        id: star
        readonly property bool shown: root.row.starred === true || hover.hovered
        visible: shown
        anchors { right: root.row.starred ? time.left : parent.right; rightMargin: root.row.starred ? 0 : 8; verticalCenter: parent.verticalCenter }
        icon: root.row.starred ? "starred" : "star"; tint: root.row.starred ? Theme.c.gold : Theme.c.soft; lit: root.row.starred ? Theme.c.gold : Theme.c.text
        hint: root.row.starred ? "Remove the star" : "Star"; key: root.chosen ? "Ctrl+S" : ""
        onPressed: ui.star(root.at)
    }
    Drag_ { key: pic.key; at: root.at; when: root.row.kind === "image" }
}
