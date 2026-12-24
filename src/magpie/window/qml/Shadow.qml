import QtQuick

// The card's shadow in eight pieces. BorderImage would be the obvious thing, but on the graphics card it leaves out the sides.
Item {
    id: root
    property int radius: 0
    property int spread: 0
    readonly property int corner: 2 * spread + radius
    Repeater {
        model: 9
        Image {
            required property int index
            readonly property int column: index % 3
            readonly property int row: Math.floor(index / 3)
            visible: index !== 4
            source: visible ? "image://magpie/shadow/" + root.radius + "/" + root.spread + "/" + column + "/" + row : ""
            fillMode: Image.Stretch
            x: column === 0 ? 0 : column === 1 ? root.corner : root.width - root.corner
            y: row === 0 ? 0 : row === 1 ? root.corner : root.height - root.corner
            width: column === 1 ? root.width - 2 * root.corner : root.corner
            height: row === 1 ? root.height - 2 * root.corner : root.corner
        }
    }
}
