import QtQuick

// The crop box before it is applied: the rest of the picture in shade, thirds, a frame and eight handles.
Item {
    id: root
    property real dpr: 1
    readonly property var c: board.cropBox
    readonly property rect sheet: Qt.rect(board.picRect.x / dpr, board.picRect.y / dpr, board.picRect.width / dpr, board.picRect.height / dpr)
    readonly property real bx: Math.round(c.x || 0) / dpr
    readonly property real by: Math.round(c.y || 0) / dpr
    readonly property real bw: Math.round(c.w || 0) / dpr
    readonly property real bh: Math.round(c.h || 0) / dpr
    readonly property real one: 1 / dpr
    readonly property color shade: Qt.rgba(0, 0, 0, 0.58)

    Rectangle { x: root.sheet.x; y: root.sheet.y; width: root.sheet.width; height: Math.max(0, root.by - y); color: root.shade }
    Rectangle { x: root.sheet.x; y: root.by + root.bh; width: root.sheet.width; height: Math.max(0, root.sheet.y + root.sheet.height - y); color: root.shade }
    Rectangle { x: root.sheet.x; y: root.by; width: Math.max(0, root.bx - x); height: root.bh; color: root.shade }
    Rectangle { x: root.bx + root.bw; y: root.by; width: Math.max(0, root.sheet.x + root.sheet.width - x); height: root.bh; color: root.shade }
    Repeater {
        model: 2
        Item {
            required property int index
            Rectangle { x: root.bx + root.bw * (index + 1) / 3; y: root.by; width: root.one; height: root.bh; color: Qt.rgba(1, 1, 1, 0.35) }
            Rectangle { x: root.bx; y: root.by + root.bh * (index + 1) / 3; width: root.bw; height: root.one; color: Qt.rgba(1, 1, 1, 0.35) }
        }
    }
    Rectangle { x: root.bx; y: root.by; width: root.bw; height: root.bh; color: "transparent"; border.width: root.one; border.color: Qt.rgba(1, 1, 1, 0.95) }
    Repeater {
        model: root.c.handles ? root.c.handles.length : 0
        delegate: Dot {
            required property int index
            readonly property var h: root.c.handles && root.c.handles[index]
            x: h ? Math.round((h.x / root.dpr - width / 2) * root.dpr) / root.dpr : 0
            y: h ? Math.round((h.y / root.dpr - height / 2) * root.dpr) / root.dpr : 0
        }
    }
}
