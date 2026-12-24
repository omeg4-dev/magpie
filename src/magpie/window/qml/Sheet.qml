import QtQuick

// The scrolling part of every tab. Where things lie was worked out in Python, in device pixels; a fixed set of cells is
// used over and over, each for the entry whose number leaves the cell's own number as the remainder.
Item {
    id: root
    property string kind: ""
    property Component cell
    property int pool: 16
    property int radius: Theme.boxRadius
    property bool ring: true                                    // the selection is a ring around, not a ground below
    property var lay: ({ boxes: [], heads: [], height: 0 })
    readonly property int count: lay.boxes.length / 4
    property real contentY: 0
    readonly property int bleed: 8                              // room for the ring around the first column
    readonly property real contentHeight: lay.height / Theme.dpr + 20
    readonly property real last: Math.max(0, contentHeight - height)
    readonly property real shownY: Math.round(contentY * Theme.dpr) / Theme.dpr
    readonly property int first: firstAt(shownY - 40)
    readonly property bool gliding: glide.running
    // The cells begin at entry `lead`. It follows the scrolling a cell or two per frame, so that a row which comes near is not
    // filled in one go: four cards at once cost a frame. What is in view never waits for that, see follow().
    property int margin: 40
    property int lead: 0
    onShownYChanged: follow(0)
    onHeightChanged: follow(0)
    FrameAnimation { running: root.visible && root.lead !== root.firstAt(root.shownY - root.margin); onTriggered: root.follow(1) }
    property var old: null
    property int cut: 0
    property int rev: -1
    property int key: -1                                        // which layout this is; see Bridge.layoutKey
    Connections { target: ui; function onRevChanged() { if (ui.kind === root.kind) root.rev = ui.rev } }
    Component.onCompleted: if (ui.kind === kind) rev = ui.rev
    property int by: 0
    property real morph: 1
    property bool still: true                                   // no gliding selection while the list itself changes
    signal opened(int at)
    clip: true

    function firstAt(y) {
        const b = lay.boxes, d = y * Theme.dpr
        let lo = 0, hi = count - 1
        while (lo < hi) { const m = (lo + hi) >> 1; if (b[m * 4 + 1] + b[m * 4 + 3] < d) lo = m + 1; else hi = m }
        return Math.max(0, lo)
    }
    function follow(step) {
        const near = firstAt(shownY - margin), away = Math.abs(near - lead)
        if (!away) return
        const end = firstAt(shownY + height + bleed)
        if (away > 12 || lead > firstAt(shownY - bleed) || lead + pool <= end) lead = near
        else if (step) lead += Math.sign(near - lead) * Math.ceil(away / 4)
    }
    function place(at, k) {
        if (at < 0 || at >= count) return 0
        const now = lay.boxes[at * 4 + k] / Theme.dpr
        if (morph >= 1 || !old) return now
        const was = at < cut ? at : by < 0 ? at - by : at < cut + by ? -1 : at - by
        if (was < 0 || was * 4 >= old.length) return now
        const from = old[was * 4 + k] / Theme.dpr
        return from + (now - from) * morph
    }
    function take(next) {
        const before = first, y = contentY, had = count, shift = shownY
        still = true
        change.stop(); glide.stop()
        old = lay.boxes
        let keep = -1, off = 0
        if (next.how !== "fresh" || next.stay) { keep = y > 1 && had ? ui.nowAt(before) : -1; off = had ? old[before * 4 + 1] / Theme.dpr - shift : 0 }
        cut = next.cut; by = next.by
        const moves = next.how === "moved" && ui.motion && ui.settled && Math.abs(by) === 1 && !(by > 0 && y > 1 && cut <= before)
        morph = moves ? 0 : 1
        lay = next
        if (next.how === "fresh" && !next.stay) contentY = 0
        else if (keep >= 0 && !moves) contentY = Math.min(last, next.boxes[keep * 4 + 1] / Theme.dpr - off)
        else contentY = Math.min(contentY, last)
        lead = firstAt(shownY - margin)
        if (moves) change.restart()
        Qt.callLater(() => still = false)
    }
    function by_(step) { glide.to = Math.max(0, Math.min(last, (glide.running ? glide.to : contentY) + step)); glide.restart() }
    function go(y, now) {
        const to = Math.max(0, Math.min(last, y))
        if (now || !Theme.normal) { glide.stop(); contentY = to } else { glide.to = to; glide.restart() }
    }
    function reveal(at, now) {
        if (at < 0 || at >= count) return
        const y = lay.boxes[at * 4 + 1] / Theme.dpr, h = lay.boxes[at * 4 + 3] / Theme.dpr
        const head = lay.heads.find((q) => q.first <= at && q.first + 12 > at && lay.boxes[q.first * 4 + 1] === lay.boxes[at * 4 + 1])
        const above = kind !== "list" && head ? 68 : 8, from = glide.running ? glide.to : contentY
        if (y - above < from) go(y - above, now)
        else if (y + h + 20 > from + height) go(y + h + 20 - height, now)
    }
    NumberAnimation { id: glide; target: root; property: "contentY"; duration: Theme.normal; easing.type: Easing.OutCubic }
    NumberAnimation { id: change; target: root; property: "morph"; to: 1; duration: Theme.normal; easing.type: Easing.OutCubic }

    Item {
        id: field
        x: root.bleed; y: -root.shownY; width: root.width - x
        Rectangle {
            id: ground
            visible: !root.ring && ui.at >= 0 && root.count > 0
            x: root.place(ui.at, 0); y: root.place(ui.at, 1); width: root.place(ui.at, 2); height: root.place(ui.at, 3)
            radius: root.radius; color: Theme.c.chosen
            Behavior on y { enabled: !root.still && ui.settled && root.morph >= 1; NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
        }
        Repeater {
            model: root.pool
            Loader {
                id: slot
                required property int index
                readonly property int at: { const n = root.pool, f = root.lead; return f + ((index - f % n) + n) % n }
                readonly property bool there: at < root.count
                readonly property bool fresh: root.morph < 1 && root.by > 0 && at >= root.cut && at < root.cut + root.by
                x: root.place(at, 0); y: root.place(at, 1); width: root.place(at, 2); height: root.place(at, 3)
                visible: there
                opacity: fresh ? root.morph : 1
                sourceComponent: root.cell
                onLoaded: { item.place = Qt.binding(() => root.kind + slot.index); item.rev = Qt.binding(() => root.rev); item.at = Qt.binding(() => slot.there ? slot.at : -1) }
            }
        }
        Rectangle {
            id: around
            visible: root.ring && ui.at >= 0 && root.count > 0
            x: root.place(ui.at, 0) - 4; y: root.place(ui.at, 1) - 4; width: root.place(ui.at, 2) + 8; height: root.place(ui.at, 3) + 8
            radius: root.radius + 4; color: "transparent"; border { width: 2; color: Theme.c.accent }
            readonly property bool may: !root.still && ui.settled && root.morph >= 1
            Behavior on x { enabled: around.may; NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
            Behavior on y { enabled: around.may; NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
            Behavior on width { enabled: around.may; NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
            Behavior on height { enabled: around.may; NumberAnimation { duration: Theme.quick; easing.type: Easing.OutCubic } }
        }
        Repeater {
            model: root.kind === "list" ? 0 : 8
            Item {
                id: head
                required property int index
                readonly property int from: { let n = root.lay.heads.findIndex((q) => q.first > root.first); return n < 0 ? Math.max(0, root.lay.heads.length - 1) : Math.max(0, n - 1) }
                readonly property var h: root.lay.heads[from + index] || null
                visible: h !== null
                y: h ? h.y / Theme.dpr : 0; width: root.width; height: 60
                Row {
                    x: 4; anchors.bottom: parent.bottom; anchors.bottomMargin: 14; spacing: 12
                    Label { id: name; text: head.h ? head.h.name : ""; font.pixelSize: Theme.heading; font.weight: Font.DemiBold; color: over.hovered ? Theme.c.accent : Theme.c.text }
                    Label { anchors.baseline: name.baseline; text: head.h ? head.h.count : ""; color: Theme.c.soft }
                    Label { anchors.baseline: name.baseline; text: ui.only ? "Show all months" : "Show only this month"; color: Theme.c.accent; opacity: over.hovered || ui.only ? 1 : 0
                            Behavior on opacity { NumberAnimation { duration: Theme.quick } } }
                    HoverHandler { id: over; cursorShape: Qt.PointingHandCursor }
                    TapHandler { onTapped: root.month(head.h) }
                }
            }
        }
    }
    function month(h) { const back = ui.only !== ""; ui.showMonth(h.year, h.month); if (back) toMonth(h.year, h.month) }
    function toMonth(year, month) { const h = lay.heads.find((q) => q.year === year && q.month === month); if (h) go(h.y / Theme.dpr, true) }

    WheelHandler {
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: (e) => {
            if (e.pixelDelta.y) { glide.stop(); root.contentY = Math.max(0, Math.min(root.last, root.contentY - e.pixelDelta.y)) }
            else root.by_(-e.angleDelta.y * 1.25)
        }
    }
}
