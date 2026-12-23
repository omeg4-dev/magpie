import QtQuick

// The one tooltip there is. It waits a moment the first time, and follows at once from one icon to the next.
Item {
    id: root
    property Item over: null
    property string text: ""
    property string key: ""
    property string side: "top"
    property bool up: false
    function show(item, what, which, where) {
        if (!what) return
        const warm = up || cool.running
        over = item; text = what; key = which; side = where
        cool.stop()
        const p = item.mapToItem(root, 0, 0)
        box.x = Math.max(8, Math.min(root.width - box.width - 8, side === "right" ? p.x + item.width + 10 : p.x + (item.width - box.width) / 2))
        box.y = side === "right" ? p.y + (item.height - box.height) / 2 : p.y - box.height - 8
        if (warm) up = true; else wait.restart()
    }
    function hide(item) { if (over === item) { over = null; wait.stop(); if (up) { up = false; cool.restart() } } }
    Timer { id: wait; interval: 450; onTriggered: root.up = true }
    Timer { id: cool; interval: 250 }
    Rectangle {
        id: box
        width: line.width + 20; height: 32; radius: Theme.tileRadius
        color: Theme.c.text
        opacity: root.up ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
        Row {
            id: line
            x: 10; anchors.verticalCenter: parent.verticalCenter; spacing: 10
            Label { text: root.text; font.pixelSize: Theme.small; color: Theme.c.ink }
            Label { visible: root.key !== ""; text: root.key; font.pixelSize: Theme.small; font.weight: Font.DemiBold; color: Theme.c.ink; opacity: 0.8 }
        }
    }
}
