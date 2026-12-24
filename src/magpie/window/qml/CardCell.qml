import QtQuick

Item {
    id: root
    property string place: ""
    property int at: -1
    property int rev: -1
    readonly property var row: { root.rev; return at >= 0 ? ui.row(at) : ({}) }
    readonly property bool image: row.kind === "image"
    Rectangle { id: ground; anchors.fill: parent; radius: Theme.boxRadius; color: hover.hovered ? Theme.c.raised : Theme.c.tile }
    Pic { id: pic; rev: root.rev; visible: root.image; x: 8; y: 8; width: root.width - 16; height: 160; radius: 6; ground: false; place: root.place; at: root.image ? root.at : -1 }
    Item {
        visible: !root.image
        x: 16; y: 14; width: root.width - 32; height: 152; clip: true
        Label { id: site; visible: root.row.kind === "link" || root.row.kind === "path"; width: parent.width; text: root.row.title || ""; font.weight: Font.DemiBold; code: false }
        Label {
            id: body
            y: site.visible ? 26 : 0; width: parent.width; height: parent.height - y
            readonly property string kind: root.row.kind || ""
            code: kind === "code" || kind === "link" || kind === "path"
            font.pixelSize: code ? Theme.small : Theme.body - 1
            color: site.visible ? Theme.c.soft : Theme.c.text
            text: root.row.body || root.row.title || ""
            textFormat: root.row.html || (kind === "code" && text.startsWith("<pre")) ? Text.RichText : Text.PlainText
            wrapMode: kind === "code" && !root.row.short ? Text.NoWrap : kind === "link" || kind === "path" ? Text.WrapAnywhere : Text.Wrap
            lineHeight: 1.1; maximumLineCount: 8
        }
        Rectangle {                                             // a long line of code fades out; it is not cut through a letter
            visible: body.wrapMode === Text.NoWrap
            anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 32
            gradient: Gradient { orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.clear(ground.color, 0) } GradientStop { position: 0.9; color: ground.color } }
        }
    }
    Icon { x: 16; anchors { bottom: parent.bottom; bottomMargin: 13 } size: 16; name: root.row.icon || "" }
    Label { x: 40; anchors { bottom: parent.bottom; bottomMargin: 12 } text: root.row.time || ""; font.pixelSize: Theme.small; color: Theme.c.soft }
    HoverHandler { id: hover }
    TapHandler { onTapped: ui.select(root.at); onDoubleTapped: ui.do("copy") }
    IconButton {
        visible: root.row.starred === true || hover.hovered
        anchors { right: parent.right; rightMargin: 6; bottom: parent.bottom; bottomMargin: 3 }
        size: 18; icon: root.row.starred ? "starred" : "star"; tint: root.row.starred ? Theme.c.gold : Theme.c.soft; lit: root.row.starred ? Theme.c.gold : Theme.c.text
        hint: root.row.starred ? "Remove the star" : "Star"; key: root.at === ui.at ? "Ctrl+S" : ""
        onPressed: ui.star(root.at)
    }
    Drag_ { key: pic.key; at: root.at; when: root.image }
}
