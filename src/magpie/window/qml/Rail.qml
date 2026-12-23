import QtQuick

Item {
    id: root
    readonly property var tabs: [["clipboard", "list", "Clipboard"], ["grid", "cards", "Cards"], ["starred", "star", "Starred"], ["screenshots", "wall", "Screenshots"]]
    readonly property int now: tabs.findIndex((t) => t[0] === ui.mode)
    Rectangle {
        x: 8; width: 40; height: 40; radius: Theme.boxRadius
        y: 16 + root.now * 48
        color: Theme.c.chosen
        Behavior on y { enabled: ui.settled; NumberAnimation { duration: Theme.normal; easing.type: Easing.OutCubic } }
    }
    Repeater {
        model: root.tabs
        IconButton {
            required property var modelData
            required property int index
            x: 8; y: 16 + index * 48; width: 40; height: 40
            size: 22; side: "right"
            icon: modelData[1]; hint: modelData[2]; key: "Tab"
            on: index === root.now
            tint: on ? Theme.c.accent : Theme.c.railText
            onPressed: ui.setMode(modelData[0])
        }
    }
    IconButton { x: 8; anchors.bottom: parent.bottom; anchors.bottomMargin: 16; width: 40; height: 40; side: "right"; icon: "close"; hint: "Close"; key: "Esc"; tint: Theme.c.railText; onPressed: ui.do("leave") }
}
