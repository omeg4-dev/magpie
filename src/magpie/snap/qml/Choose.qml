import QtQuick
import "../../window/qml" as Kit

// Choosing on one monitor. Python says which box is bright and where the pointer is, in native pixels; the frame, the lines, the
// size, the loupe and the way they move are all made of that here.
Item {
    id: root
    objectName: "choose"
    property var stage: null
    property int index: 0
    readonly property var side: choose.side(index)
    readonly property real dpr: stage ? stage.dpr : 1
    readonly property real pix: 1 / dpr
    // What is drawn over the picture waits for the first frame, which is the screen as it was. A drag does not wait.
    // `seen` and not `stage.arrived`, which still says yes from the last time when this surface is being filled again.
    property bool seen: false
    Connections { target: root.stage; function onArrivedChanged() { root.seen = root.stage.arrived && root.visible } }
    onVisibleChanged: if (!visible) { seen = false; drop() }
    readonly property bool chrome: visible && (seen || choose.dragging)

    property bool holed: false
    readonly property rect hole: shown

    function snap(v) { return Math.round(v * dpr) / dpr }

    // From window to window the frame goes on a spring: one number from 0 to 1, a little past it (3 %), and back. Every new
    // window starts it again from wherever the frame is. Anything else is simply there.
    property rect from: Qt.rect(0, 0, 0, 0)
    property rect to: Qt.rect(0, 0, 0, 0)
    property real way: 1
    property int was: 0
    NumberAnimation { id: spring; target: root; property: "way"; from: 0; to: 1; duration: 170; easing.type: Easing.OutBack; easing.overshoot: 0.9 }

    function between(a, b, most) {
        const v = a + (b - a) * way
        return snap(most > 0 ? Math.max(0, Math.min(most, v)) : v)
    }
    readonly property rect shown: {
        if (way === 1) return to
        const l = between(from.x, to.x, width), t = between(from.y, to.y, height)
        const r = between(from.x + from.width, to.x + to.width, width), b = between(from.y + from.height, to.y + to.height, height)
        return Qt.rect(l, t, Math.max(0, r - l), Math.max(0, b - t))
    }

    // Between two windows there is a gap of a few pixels. Crossing it must not dim the screen and light it again: a window that
    // was left stays for a moment, and the next one is sprung to from there.
    Timer { id: lost; interval: 90; onTriggered: root.drop() }
    function drop() { lost.stop(); was = 0; holed = false }

    function follow() {
        const kind = side.kind
        if (kind !== 0) {
            lost.stop()
            const next = Qt.rect(side.bx / dpr, side.by / dpr, side.bw / dpr, side.bh / dpr)
            if (kind === 1 && was === 1 && ui.motion && seen) {
                // A copy: `shown` itself would be read again after `way` is back at 0, and give the start of the last spring.
                const here = Qt.rect(shown.x, shown.y, shown.width, shown.height)
                spring.stop()
                way = 0
                from = here
                to = next
                spring.start()
            } else {
                // While dragging: one write, and `shown` is `to` itself. No easing and nothing else to work out per move.
                spring.stop()
                way = 1
                to = next
            }
            was = kind
            holed = true
        } else if (was === 1 && ui.motion && seen && !choose.dragging) {
            lost.restart()
        } else {
            spring.stop()
            drop()
        }
    }
    Connections { target: root.side; function onBoxChanged() { root.follow() } }
    Component.onCompleted: follow()

    MouseArea {
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.CrossCursor
        onEntered: choose.motion(root.index, mouseX, mouseY, 0)
        onExited: choose.leave(root.index)
        onPositionChanged: (e) => choose.motion(root.index, e.x, e.y, e.modifiers)
        onPressed: (e) => choose.press(root.index, e.x, e.y, e.modifiers)
        onReleased: (e) => choose.release(root.index, e.x, e.y, e.modifiers)
        onCanceled: choose.abort(root.index)
    }

    // Cross lines where there is nothing to take, one screen pixel wide, through the pixel the loupe names.
    // Unseen they follow nothing: the ternary leaves the pointer out of their bindings.
    Item {
        id: lines
        anchors.fill: parent
        visible: root.chrome && root.side.here && !root.holed && !choose.dragging
        Rectangle { x: lines.visible ? root.side.ix / root.dpr : 0; width: root.pix; height: parent.height; color: Qt.rgba(1, 1, 1, 0.4) }
        Rectangle { y: lines.visible ? root.side.iy / root.dpr : 0; height: root.pix; width: parent.width; color: Qt.rgba(1, 1, 1, 0.4) }
    }

    // A light line outside and the accent inside: visible on a white page and on a black one.
    component Edge: Item {
        property color colour
        property real t
        Rectangle { width: parent.width; height: parent.t; color: parent.colour }
        Rectangle { y: parent.height - parent.t; width: parent.width; height: parent.t; color: parent.colour }
        Rectangle { y: parent.t; width: parent.t; height: Math.max(0, parent.height - 2 * parent.t); color: parent.colour }
        Rectangle { x: parent.width - parent.t; y: parent.t; width: parent.t; height: Math.max(0, parent.height - 2 * parent.t); color: parent.colour }
    }
    Item {
        id: frame
        x: root.shown.x; y: root.shown.y; width: root.shown.width; height: root.shown.height
        opacity: root.chrome && root.holed ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { enabled: root.visible && !choose.dragging; NumberAnimation { duration: ui.motion ? 110 : 0 } }
        Edge { x: -root.pix; y: -root.pix; width: parent.width + 2 * root.pix; height: parent.height + 2 * root.pix; t: root.pix; colour: Qt.rgba(1, 1, 1, 0.9) }
        Edge { anchors.fill: parent; t: Math.min(2 * root.pix, parent.width / 2, parent.height / 2); colour: Kit.Theme.c.accent }
    }

    // Where the loupe is going to be: right of and below the pointer, the other side of it near an edge.
    readonly property int sideX: side.px + 26 + 112 < width - 8 ? 1 : -1
    readonly property int sideY: side.py + 26 + 112 < height - 40 ? 1 : -1

    // The size in pixels: below the box, else above it, else inside it, and out of the way of the loupe if it can be.
    ChoosePill {
        id: size
        objectName: "size"
        dpr: root.dpr
        text: root.side.bw + " × " + root.side.bh
        opacity: frame.opacity
        visible: opacity > 0
        readonly property rect box: root.shown
        readonly property real across: root.snap(Math.max(6, Math.min(root.width - width - 6, box.x + box.width / 2 - width / 2)))
        function clear(top) {
            if (!root.side.here) return true
            const lx = root.side.px + root.sideX * 82 - 74, ly = root.side.py + root.sideY * 82 - 60
            return across + width < lx || across > lx + 148 || top + height < ly || top > ly + 154
        }
        x: across
        y: {
            const below = box.y + box.height + 10, above = box.y - height - 10
            const under = below + height < root.height - 6, over = above > 6
            if (under && clear(below)) return root.snap(below)
            if (over && clear(above)) return root.snap(above)
            const inside = Math.max(6, Math.min(root.height - height - 6, box.y + box.height - height - 10))
            return root.snap(clear(inside) ? inside : under ? below : over ? above : inside)
        }
    }

    // The loupe and what it reads. The pointer's part of its place is followed at once; only the change of sides slides.
    Item {
        id: glass
        objectName: "loupe"
        property real sx: root.sideX
        property real sy: root.sideY
        Behavior on sx { enabled: glass.visible && ui.motion; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        Behavior on sy { enabled: glass.visible && ui.motion; NumberAnimation { duration: 130; easing.type: Easing.OutCubic } }
        readonly property bool wanted: root.chrome && root.side.here
        opacity: wanted ? 1 : 0
        scale: wanted ? 1 : 0.9
        visible: opacity > 0
        Behavior on opacity { enabled: root.visible; NumberAnimation { duration: ui.motion ? 110 : 0 } }
        Behavior on scale { enabled: root.visible; NumberAnimation { duration: ui.motion ? 140 : 0; easing.type: Easing.OutCubic } }
        x: root.snap(root.side.px + sx * 82 - 56)
        y: root.snap(root.side.py + sy * 82 - 56)
        width: 112
        height: 112
        Loupe {
            // The frozen screen is the Image that lies first under the stage's parts.
            ground: {
                const found = root.stage && root.stage.picture !== "" ? root.parent.children : []
                for (let n = 0; n < found.length; n++)
                    if (found[n].source !== undefined) return found[n]
                return null
            }
            dpr: root.dpr
            ix: root.side.ix
            iy: root.side.iy
        }
        ChoosePill {
            dpr: root.dpr
            text: root.side.flash !== "" ? root.side.flash : root.side.ix + ", " + root.side.iy + "  " + root.side.colour
            x: root.snap(Math.max(6, Math.min(root.width - width - 6, glass.x + 56 - width / 2))) - glass.x
            y: root.snap(120)
        }
    }

    ChooseHint {
        objectName: "hint"
        x: root.snap((root.width - width) / 2)
        y: root.snap(34)
        readonly property bool wanted: root.chrome && choose.hint && root.side.here
        opacity: wanted ? 1 : 0
        visible: opacity > 0
        // By where it is going: `choose.hint` itself may not have reached this binding yet when the fade starts.
        Behavior on opacity { id: fade; enabled: root.visible; NumberAnimation { duration: ui.motion ? (fade.targetValue > 0 ? 190 : 90) : 0 } }
    }
}
