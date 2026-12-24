import QtQuick

// The selected entry beside the list: what it is on top, what is known about it and what can be done with it below.
Item {
    id: root
    readonly property var e: ui.chosen
    readonly property bool there: ui.at >= 0 && ui.total > 0
    Rectangle { anchors.fill: parent; color: Theme.c.pane; topRightRadius: Theme.cardRadius; bottomRightRadius: Theme.cardRadius }
    Item {
        id: stage
        visible: root.there
        x: 0; y: 0; width: parent.width; height: Math.round((parent.height - foot.height - 48) / 4) * 4
        Words { objectName: "words"; anchors.fill: parent; visible: !root.e.image }
        Item {
            id: room
            anchors { fill: parent; margins: 24 }
            visible: root.e.image === true
            readonly property var box: { root.e; return root.visible ? ui.fit(ui.at, Math.round(width * Theme.dpr), Math.round(height * Theme.dpr)) : [0, 0, 0, 0] }
            Pic { id: pic;
                x: room.box[0] / Theme.dpr; y: room.box[1] / Theme.dpr; width: room.box[2] / Theme.dpr; height: room.box[3] / Theme.dpr
                place: "preview"; at: room.visible && root.visible ? ui.at : -1; whole: true
                TapHandler { onTapped: ui.setBig(true) }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                Drag_ { key: pic.key; at: ui.at; when: true }
            }
        }
    }
    Column {
        id: foot
        visible: root.there
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 24 }
        spacing: 16
        Label { width: parent.width; visible: !!root.e.read; text: root.e.read || ""; textFormat: Text.RichText; wrapMode: Text.Wrap; font.pixelSize: Theme.small; color: Theme.c.soft }
        Facts { width: parent.width }
        Actions {}
    }
}
