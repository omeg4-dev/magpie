import QtQuick

// One entry with the whole window to itself. A picture grows out of its tile and is shown pixel for pixel if it fits.
Item {
    id: root
    readonly property var e: ui.chosen
    property var from: null                                     // the tile it grows out of: [x, y, w, h] in here
    property real grown: 1
    visible: ui.big
    readonly property var box: { root.e; ui.big; return ui.fit(ui.at, Math.round(stage.width * Theme.dpr), Math.round(stage.height * Theme.dpr)) }
    function open(rect) { from = rect; ui.setBig(true); if (from && ui.motion && ui.settled) { grown = 0; grow.restart() } else grown = 1 }
    NumberAnimation { id: grow; target: root; property: "grown"; to: 1; duration: Theme.slow; easing.type: Easing.OutCubic }
    Rectangle { anchors.fill: parent; color: Theme.c.ink; opacity: root.grown; topRightRadius: Theme.cardRadius; bottomRightRadius: Theme.cardRadius }
    TapHandler { enabled: root.visible }
    WheelHandler { enabled: root.visible && root.e.image === true; onWheel: (w) => { if (Math.abs(w.angleDelta.y) >= 120) ui.move(w.angleDelta.y < 0 ? 1 : -1, 0) } }
    Item {
        id: stage
        x: 24; y: 24; width: parent.width - 48; height: parent.height - ui.frame.bar - 24
        visible: root.e.image === true
        Pic {
            id: pic
            readonly property real k: root.grown
            readonly property var f: root.from || [0, 0, 0, 0]
            function mid(i, off) { const end = root.box[i] / Theme.dpr; return k >= 1 ? end : (f[i] - off) + (end - (f[i] - off)) * k }
            x: mid(0, stage.x); y: mid(1, stage.y); width: mid(2, 0); height: mid(3, 0)
            place: "big"; at: ui.big && root.e.image ? ui.at : -1; whole: true; radius: 4; frozen: root.grown < 1
            Drag_ { at: ui.at; when: true; key: pic.key }
        }
    }
    Words { x: Math.max(0, (parent.width - width) / 2); width: Math.min(parent.width, 860); height: parent.height - ui.frame.bar; visible: ui.big && !root.e.image; inset: 32 }
    IconButton { x: 8; anchors.verticalCenter: stage.verticalCenter; width: 40; height: 56; icon: "left"; size: 26; hint: "The one before"; key: "Left"; visible: root.e.image === true && ui.at > 0; side: "right"; onPressed: ui.move(-1, 0) }
    IconButton { anchors { right: parent.right; rightMargin: 8; verticalCenter: stage.verticalCenter } width: 40; height: 56; icon: "right"; size: 26; hint: "The next one"; key: "Right"; visible: root.e.image === true && ui.at < ui.total - 1; onPressed: ui.move(1, 0) }
    Item {
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: ui.frame.bar
        opacity: root.grown
        IconButton { id: back; x: 20; anchors.verticalCenter: parent.verticalCenter; width: 40; height: 40; icon: "back"; hint: "Back"; key: "Esc"; onPressed: ui.setBig(false) }
        Column {
            x: 76; width: parent.width - x - acts.width - 48; anchors.verticalCenter: parent.verticalCenter; spacing: 4
            Label { width: parent.width; text: root.e.name || root.e.site || (root.e.image ? "Picture" : "Text"); font.weight: Font.Medium; elide: Text.ElideMiddle }
            Row {
                spacing: 16
                Repeater { model: (root.e.line || []).concat([root.e.when || ""]); Label { required property string modelData; text: modelData; font.pixelSize: Theme.small; color: Theme.c.soft } }
            }
            Label { width: parent.width; visible: !!root.e.read; text: root.e.read || ""; textFormat: Text.RichText; wrapMode: Text.NoWrap; font.pixelSize: Theme.small; color: Theme.c.soft }
        }
        Actions { id: acts; anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter } }
    }
}
