import QtQuick
import org.kde.layershell 1.0 as LayerShell
import "../../window/qml" as Kit

// The picture that was just taken, in the corner for a few seconds: click it, pull it into another program, upload it.
Window {
    id: win
    property bool shown: false          // the flying picture has arrived (or there was none)
    property bool gone: false           // leaving: out a little to the side, and faded
    property bool soft: false           // no flight: fade in
    property string picture: ""
    property string status: ""
    property real dpr: 1                // of the monitor the card is on; `Screen.devicePixelRatio` lies here
    property real card_cx: 0
    property real card_cy: 0
    property real card_cw: 136
    property real card_ch: 76
    property real card_px: 0
    property real card_py: 0
    property real card_pw: 0
    property real card_ph: 0

    visible: false
    color: "transparent"
    LayerShell.Window.scope: "magpie-snap-preview"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    onClosing: (close) => { close.accepted = false }

    QtObject { id: tips; function show() {} function hide() {} }      // Kit.IconButton wants one; there is no room for hints

    DropArea { anchors.fill: parent; onExited: finish.dragLeft() }

    Item {
        id: card
        x: win.card_cx + (win.gone ? 24 : 0); y: win.card_cy
        width: win.card_cw; height: win.card_ch
        // Two numbers: being there is at once (the flying picture already lies on top), except without a flight; leaving fades, and the
        // pointer coming back turns that round from wherever it has got to.
        property real there: win.shown ? 1 : 0
        property real stay: win.gone ? 0 : 1
        opacity: there * stay
        Behavior on x { enabled: win.shown; NumberAnimation { duration: Kit.Theme.slow; easing.type: Easing.OutCubic } }
        Behavior on there { enabled: win.soft; NumberAnimation { duration: Kit.Theme.slow } }
        Behavior on stay { enabled: win.shown; NumberAnimation { duration: Kit.Theme.slow } }

        Kit.Shadow { x: -18; y: -18; width: parent.width + 36; height: parent.height + 36; radius: 12; spread: 18 }
        Rectangle { anchors.fill: parent; radius: 12; color: Kit.Theme.c.ink; border.color: Kit.Theme.c.edge; border.width: 1 / win.dpr }
        Image { x: win.card_px; y: win.card_py; width: win.card_pw; height: win.card_ph; source: win.picture; cache: false; asynchronous: false; smooth: true }

        HoverHandler { id: over; cursorShape: Qt.PointingHandCursor; onHoveredChanged: finish.hover(hovered) }
        MouseArea {
            id: hand
            anchors.fill: parent
            property point at
            property bool pulled: false
            onPressed: (e) => { at = Qt.point(e.x, e.y); pulled = false }
            onPositionChanged: (e) => { if (pressed && !pulled && Math.hypot(e.x - at.x, e.y - at.y) > 8) { pulled = true; finish.drag() } }
            onClicked: if (!pulled) finish.click()
        }

        component Chip: Rectangle {
            id: chip
            property alias icon: button.icon
            property string drawing: ""
            signal pressed()
            width: 28; height: 28; radius: 9
            color: Kit.Theme.clear(Kit.Theme.c.ink, 0.88)
            opacity: over.hovered && win.status === "" ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Kit.Theme.quick } }
            Kit.IconButton { id: button; anchors.fill: parent; implicitWidth: 28; implicitHeight: 28; size: 16; tint: Kit.Theme.c.text; onPressed: chip.pressed() }
            Image {
                anchors.centerIn: parent; width: 16; height: 16; visible: chip.drawing !== ""
                sourceSize: Qt.size(32 * win.dpr, 32 * win.dpr)
                source: chip.drawing === "" ? "" : "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='"
                    + encodeURIComponent(String(Kit.Theme.c.text)) + "' stroke-width='1.7' stroke-linecap='round' stroke-linejoin='round'><path d='" + chip.drawing + "'/></svg>"
            }
        }
        Chip { x: 6; y: 6; drawing: "M12 15V4M7.5 8.5 12 4l4.5 4.5M5 15v3a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-3"; onPressed: finish.upload() }
        Chip { x: parent.width - width - 6; y: 6; icon: "close"; onPressed: finish.dismiss() }

        Rectangle {
            visible: win.status !== ""
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height - height - 7
            width: word.width + 20; height: 26; radius: Kit.Theme.tileRadius
            color: Kit.Theme.clear(Kit.Theme.c.ink, 0.92)
            Kit.Label { id: word; anchors.centerIn: parent; text: win.status; font.pixelSize: Kit.Theme.small }
        }
    }
}
