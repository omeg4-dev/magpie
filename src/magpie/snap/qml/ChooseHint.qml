import QtQuick
import "../../window/qml" as Kit

// The keys, named once for somebody who opened the screenshot and then waited. Gone at the first press.
Item {
    id: root
    width: card.width
    height: card.height

    // Eight pieces: spread + radius may not be more than half the card's height, or their middles turn inside out and show as bands.
    Kit.Shadow { x: -12; y: -8; width: card.width + 24; height: card.height + 24; radius: 10; spread: 12 }
    Rectangle {
        id: card
        width: line.width + 24; height: 44
        radius: Kit.Theme.boxRadius
        color: Kit.Theme.clear(Kit.Theme.c.ink, 0.96)
        border { width: 1; color: Kit.Theme.c.edge }
        Row {
            id: line
            x: 12; anchors.verticalCenter: parent.verticalCenter
            spacing: 18
            Repeater {
                model: [["Drag", "region"], ["Click", "window"], ["Space", "move"], ["C", "colour"], ["Enter", "screen"], ["Esc", "cancel"]]
                Row {
                    required property var modelData
                    spacing: 7
                    Rectangle {
                        width: cap.implicitWidth + 14; height: 24
                        radius: Kit.Theme.tileRadius
                        color: Kit.Theme.c.raised
                        Kit.Label { id: cap; anchors.centerIn: parent; text: modelData[0]; font.pixelSize: Kit.Theme.small; font.weight: Font.DemiBold }
                    }
                    Kit.Label { anchors.verticalCenter: parent.verticalCenter; text: modelData[1]; font.pixelSize: Kit.Theme.small; color: Kit.Theme.c.soft }
                }
            }
        }
    }
}
