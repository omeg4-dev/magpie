import QtQuick

// Where in time you are. Quiet until the pointer comes near or something scrolls; pulled, it names the month.
// It points at a line that itself runs from the top of the view to its bottom, so the very last month can be chosen too.
Item {
    id: root
    required property Item sheet
    readonly property var heads: sheet.lay.heads
    readonly property real whole: sheet.lay.height / Theme.dpr
    readonly property bool useful: sheet.last > 0
    readonly property bool near: hover.hovered || pull.active
    readonly property real part: useful ? sheet.contentY / sheet.last : 0
    property bool force: false
    property real position: 0
    onPositionChanged: sheet.go(position, true)
    property bool lately: false
    readonly property var month: monthAt(part * whole)
    readonly property int thumb: 44
    function monthAt(y) { let at = 0; for (let i = 0; i < heads.length; ++i) if (heads[i].y / Theme.dpr <= y + 0.5) at = i; return heads[at] || null }
    function to(y) { sheet.go(Math.max(0, Math.min(1, (y - thumb / 2) / (height - thumb))) * sheet.last, true) }
    Connections { target: root.sheet; function onContentYChanged() { if (ui.settled) { root.lately = true; rest.restart() } } }
    Timer { id: rest; interval: 900; onTriggered: root.lately = false }
    readonly property bool shown: useful && (near || lately || force)

    Rectangle {                                                 // the years need a calm ground when pictures lie below
        anchors { right: parent.right; top: parent.top; bottom: parent.bottom } width: 84
        opacity: root.near || root.force ? 1 : 0
        visible: opacity > 0 && root.useful
        Behavior on opacity { NumberAnimation { duration: Theme.quick } }
        gradient: Gradient { orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.clear(Theme.c.ink, 0) } GradientStop { position: 0.45; color: Theme.clear(Theme.c.ink, 0.94) } GradientStop { position: 1; color: Theme.c.ink } }
        Repeater {
            model: {
                const out = []; let last = -99, year = 0
                for (const h of root.heads) {
                    if (h.year === year) continue
                    year = h.year
                    const y = h.y / Theme.dpr / Math.max(1, root.whole) * (root.height - root.thumb) + root.thumb / 2
                    if (y - last >= 24) { out.push({ y: y, year: String(h.year) }); last = y }
                }
                return out
            }
            Label { required property var modelData; anchors { right: parent.right; rightMargin: 22 } y: modelData.y - height / 2; text: modelData.year; font.pixelSize: Theme.small; color: Theme.c.soft }
        }
    }
    Rectangle {
        id: grip
        property real w: root.near || root.force ? 8 : 4
        anchors { right: parent.right; rightMargin: (root.width - w) / 2 }
        width: w; height: root.thumb; radius: w / 2
        y: root.part * (root.height - height)
        color: root.near || root.force ? Theme.c.accent : Theme.c.soft
        opacity: root.shown ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Theme.normal } }
        Behavior on w { NumberAnimation { duration: Theme.quick } }
    }
    Rectangle {
        visible: (pull.active || root.force) && root.month !== null && root.useful
        anchors { right: parent.right; rightMargin: 74 } y: Math.max(0, Math.min(root.height - height, grip.y + (grip.height - height) / 2))
        width: name.width + 32; height: 44; radius: Theme.boxRadius; color: Theme.c.accent
        Label { id: name; anchors.centerIn: parent; text: root.month ? root.month.name : ""; font.pixelSize: Theme.title; font.weight: Font.DemiBold; color: Theme.c.onAccent }
    }
    HoverHandler { id: hover; enabled: root.useful; margin: 10 }
    DragHandler { id: pull; enabled: root.useful; target: null; dragThreshold: 0; onCentroidChanged: if (active) root.to(centroid.position.y) }
    TapHandler { enabled: root.useful; gesturePolicy: TapHandler.ReleaseWithinBounds; onPressedChanged: if (pressed) root.to(point.position.y) }
}
