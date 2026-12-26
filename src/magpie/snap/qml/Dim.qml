import QtQuick
import QtQuick.Window

// Everything but the hole, at 0.54 black. Four pieces around it and a fifth that closes it: they share their edges exactly, so
// there is no hairline and no spot that is dimmed twice. Used while choosing and while editing.
Item {
    id: root
    property bool shade: false
    property bool holed: false
    property rect hole: Qt.rect(0, 0, 0, 0)

    // While fading out the hole stays as it was: what goes is the dark around it, not the cut-out into the dark.
    readonly property bool going: !shade && veil.opacity > 0
    property rect at: Qt.rect(0, 0, 0, 0)
    property bool open: false
    Binding { target: root; property: "at"; value: root.hole; when: !root.going && root.holed; restoreMode: Binding.RestoreNone }
    Binding { target: root; property: "open"; value: root.holed; when: !root.going; restoreMode: Binding.RestoreNone }

    // Laid out in the monitor's own pixels, whole numbers, and shrunk as one: a fraction of a pixel cannot creep in between two
    // pieces, on the graphics card or without it.
    readonly property real k: Window.window && Window.window.dpr ? Window.window.dpr : 1
    readonly property real x0: Math.round(at.x * k)
    readonly property real y0: Math.round(at.y * k)
    readonly property real x1: Math.round((at.x + at.width) * k)
    readonly property real y1: Math.round((at.y + at.height) * k)
    // A selection being dragged out is bright from its first pixel; only a hole that comes or goes by itself is faded.
    readonly property bool quick: typeof choose !== "undefined" && choose !== null && choose.dragging

    component Black: Rectangle { color: Qt.rgba(0, 0, 0, 0.54) }

    Item {
        id: veil
        width: Math.round(root.width * root.k)
        height: Math.round(root.height * root.k)
        transformOrigin: Item.TopLeft
        scale: 1 / root.k
        opacity: root.shade ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { id: fade; NumberAnimation { duration: ui.motion ? (root.shade ? 110 : 90) : 0 } }

        Black { width: veil.width; height: root.y0 }
        Black { y: root.y1; width: veil.width; height: veil.height - root.y1 }
        Black { y: root.y0; width: root.x0; height: root.y1 - root.y0 }
        Black { x: root.x1; y: root.y0; width: veil.width - root.x1; height: root.y1 - root.y0 }
        Black {
            x: root.x0; y: root.y0; width: root.x1 - root.x0; height: root.y1 - root.y0
            opacity: root.open ? 0 : 1
            visible: opacity > 0
            Behavior on opacity { enabled: !root.quick && veil.opacity > 0; NumberAnimation { duration: ui.motion ? 110 : 0 } }
        }
    }

    // A surface that is shown again starts clear, even if the last fade never got to its end.
    Connections {
        target: root.Window.window
        ignoreUnknownSignals: true
        function onArrivedChanged() {
            if (root.Window.window.arrived || root.shade) return
            fade.enabled = false
            veil.opacity = 1
            veil.opacity = 0
            veil.opacity = Qt.binding(() => root.shade ? 1 : 0)
            fade.enabled = true
        }
    }
}
