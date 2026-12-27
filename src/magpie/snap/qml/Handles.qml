import QtQuick
import "../../window/qml" as Kit

// What can be taken hold of: the handles of the selected mark, and soft bars on the edges of the cut-out when the hand comes near.
Item {
    id: root
    property real dpr: 1
    property rect frame: Qt.rect(0, 0, 0, 0)
    readonly property var chosen: board.selection
    readonly property var edges: board.edges

    function px(v) { return Math.round(v * dpr) / dpr }

    Item {
        readonly property var o: root.chosen.outline
        visible: o !== undefined
        x: board.picRect.x / root.dpr - 2 / root.dpr
        y: board.picRect.y / root.dpr - 2 / root.dpr
        width: board.picRect.width / root.dpr + 4 / root.dpr
        height: board.picRect.height / root.dpr + 4 / root.dpr
        clip: true
        Rectangle {
            readonly property var o: root.chosen.outline
            x: o ? root.px(o.x / root.dpr) - 1 / root.dpr - parent.x : 0
            y: o ? root.px(o.y / root.dpr) - 1 / root.dpr - parent.y : 0
            width: o ? root.px(o.w / root.dpr) + 2 / root.dpr : 0
            height: o ? root.px(o.h / root.dpr) + 2 / root.dpr : 0
            color: "transparent"; border.width: 3 / root.dpr; border.color: Qt.rgba(0, 0, 0, 0.35)
            Rectangle { anchors.fill: parent; anchors.margins: 1 / root.dpr; color: "transparent"; border.width: 1 / root.dpr; border.color: Qt.rgba(1, 1, 1, 0.95) }
        }
    }
    Repeater {
        model: root.chosen.handles ? root.chosen.handles.length : 0
        delegate: Dot {
            required property int index
            readonly property var h: root.chosen.handles && root.chosen.handles[index]
            x: h ? root.px(h.x / root.dpr - width / 2) : 0
            y: h ? root.px(h.y / root.dpr - height / 2) : 0
        }
    }

    Repeater {
        model: ["nw", "n", "ne", "e", "se", "s", "sw", "w"]
        delegate: Rectangle {
            required property string modelData
            readonly property bool hot: root.edges.hot === modelData
            readonly property bool side: modelData.length === 1
            readonly property bool across: modelData === "n" || modelData === "s"
            readonly property real span: across ? root.frame.width : root.frame.height
            readonly property real long_: Math.min(30, span / 3)
            readonly property real dotSize: Math.min(root.frame.width, root.frame.height) < 28 ? 7 : 9
            readonly property real mx: modelData.indexOf("w") >= 0 ? root.frame.x : modelData.indexOf("e") >= 0 ? root.frame.x + root.frame.width : root.frame.x + root.frame.width / 2
            readonly property real my: modelData.indexOf("n") >= 0 ? root.frame.y : modelData.indexOf("s") >= 0 ? root.frame.y + root.frame.height : root.frame.y + root.frame.height / 2
            width: side ? (across ? long_ : 5) : dotSize
            height: side ? (across ? 5 : long_) : dotSize
            x: root.px(mx - width / 2); y: root.px(my - height / 2)
            radius: Math.min(width, height) / 2
            color: hot ? Kit.Theme.c.primary : "white"
            border.width: 1; border.color: Qt.rgba(0, 0, 0, 0.35)
            opacity: root.edges.near ? (hot ? 1 : 0.7) : 0
            visible: opacity > 0 && (!side || span >= 28 || hot)
            scale: hot ? 1.25 : 1
            Behavior on opacity { NumberAnimation { duration: ui.motion ? 110 : 0 } }
            Behavior on scale { NumberAnimation { duration: ui.motion ? 140 : 0; easing.type: Easing.OutBack } }
        }
    }
}
