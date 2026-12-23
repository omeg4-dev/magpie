import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell

// The surface. It always has the size of the large card and is clear; Python says where it goes and what of it takes clicks.
Window {
    id: win
    property int leftGap: 0
    property int topGap: 0
    property bool keys: false
    property alias panel: panel
    visible: false
    color: "transparent"
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
    LayerShell.Window.margins.left: win.leftGap
    LayerShell.Window.margins.top: win.topGap
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: win.keys ? LayerShell.Window.KeyboardInteractivityExclusive : LayerShell.Window.KeyboardInteractivityNone
    onClosing: (close) => { close.accepted = false; ui.do("leave") }
    Panel { id: panel; objectName: "panel"; anchors.fill: parent; opacity: ui.shown ? 1 : 0 }
}
