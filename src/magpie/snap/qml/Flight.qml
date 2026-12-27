import QtQuick
import "../../window/qml" as Kit

// The picture's way into the corner. The frame itself flies, pushed by a transform that is taken off again afterwards;
// under it the card of the preview grows, and over it the preview's own small picture fades in, so that at the end the
// two are the same pixels and the surface can go. Python only says from where to where (finish.takeoff).
Item {
    id: flight
    property var stage: null
    property var view: null
    anchors.fill: parent

    property var plan: null             // the destination, in the stage's logical pixels
    property var from: null             // where the frame is seen at Enter
    property var item: null             // the frame that is flying
    property var saved: ({})
    property real t: 0
    property string picture: ""

    function out(v, p) { return 1 - Math.pow(1 - v, p) }
    function settle(v) { const c = 0.45, u = v - 1; return 1 + (c + 1) * u * u * u + c * u * u }    // a hair past, and back
    function mix(a, b, k) { return a + (b - a) * k }

    // Where the picture is now: it shrinks quickly, moves sideways first and drops into place, so the way is an arc.
    readonly property real grow: out(t, 3)
    readonly property rect now: {
        if (!plan || !from) return Qt.rect(0, 0, 0, 0)
        const w = mix(from.width, plan.w, grow), h = mix(from.height, plan.h, grow)
        const x = mix(from.x + from.width / 2, plan.x + plan.w / 2, settle(t))
        const y = mix(from.y + from.height / 2, plan.y + plan.h / 2, settle(Math.pow(t, 1.3)))
        return Qt.rect(x - w / 2, y - h / 2, w, h)
    }

    function start(p) {
        restore()
        const f = view ? view.frame : null
        if (!f || !(f.width > 0) || !(f.height > 0)) { finish.flew(); return }
        from = f.mapToItem(flight, 0, 0, f.width, f.height)
        const push = [shrink.createObject(f), shift.createObject(f)]
        const transforms = []
        for (let i = 0; i < f.transform.length; ++i) transforms.push(f.transform[i])
        const keep = { transforms: transforms, push: push, opacity: f.opacity, at: f.mapToItem(f.parent, 0, 0, f.width, f.height), clips: [] }
        for (let up = f.parent; up && up !== flight.parent; up = up.parent)
            if (up.clip) { keep.clips.push(up); up.clip = false }
        f.transform = transforms.concat(push)
        saved = keep
        item = f
        plan = p
        t = 0
        move()
        run.restart()
    }

    function move() {
        if (!item) return
        const to = flight.mapToItem(item.parent, now.x, now.y, now.width, now.height)
        const kx = to.width / saved.at.width, ky = to.height / saved.at.height
        saved.push[0].xScale = kx
        saved.push[0].yScale = ky
        saved.push[1].x = to.x - item.x - kx * (saved.at.x - item.x)
        saved.push[1].y = to.y - item.y - ky * (saved.at.y - item.y)
        item.opacity = little.opacity >= 1 && little.status === Image.Ready ? 0 : saved.opacity
    }
    onNowChanged: move()

    // Everything the flight touched is as it was: the next screenshot starts clean.
    function restore() {
        run.stop()
        if (item) {
            item.transform = saved.transforms
            item.opacity = saved.opacity
            for (const up of saved.clips) up.clip = true
            for (const push of saved.push) push.destroy()
        }
        item = null
        saved = ({})
        plan = null
        from = null
        t = 0
        picture = ""
    }

    Component { id: shrink; Scale { } }
    Component { id: shift; Translate { } }
    NumberAnimation { id: run; objectName: "flightRun"; target: flight; property: "t"; from: 0; to: 1; duration: 220; onFinished: finish.flew() }

    Connections {
        target: finish
        function onTakeoff(p) { flight.start(p) }
        function onPicture(url) { if (flight.plan) flight.picture = url }
        function onAbort() { flight.restore() }
    }
    Connections {
        target: flight.stage
        ignoreUnknownSignals: true
        function onVisibleChanged() { if (!flight.stage.visible) flight.restore() }
    }

    // Under the flying picture: the card it will lie on. It is a child of the parent so that it can be below the board.
    Item {
        id: under
        parent: flight.parent
        z: -1
        visible: flight.plan !== null
        readonly property var p: flight.plan || ({ x: 0, y: 0, w: 0, h: 0, cx: 0, cy: 0, cw: 0, ch: 0, spread: 18 })
        readonly property real k: flight.grow
        x: flight.now.x - (p.x - p.cx) * k
        y: flight.now.y - (p.y - p.cy) * k
        width: flight.now.width + (p.cw - p.w) * k
        height: flight.now.height + (p.ch - p.h) * k
        Kit.Shadow { x: -under.p.spread; y: -under.p.spread; width: parent.width + 2 * under.p.spread; height: parent.height + 2 * under.p.spread; radius: 12; spread: under.p.spread; opacity: Math.min(1, flight.t * 2) }
        Rectangle { anchors.fill: parent; radius: 12 * under.k; color: Kit.Theme.c.ink; border.color: Kit.Theme.c.edge; border.width: 1 / (flight.stage ? flight.stage.dpr : 1); opacity: Math.min(1, flight.t * 3) }
    }
    Image {
        id: little
        source: flight.picture
        cache: false; asynchronous: false; smooth: true
        x: flight.now.x; y: flight.now.y; width: flight.now.width; height: flight.now.height
        visible: flight.plan !== null && flight.picture !== ""
        opacity: Math.max(0, Math.min(1, (flight.t - 0.35) / 0.5))
        onStatusChanged: flight.move()
    }
}
