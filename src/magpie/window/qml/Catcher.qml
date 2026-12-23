import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell

// A clear surface around the card, one per monitor: a click on it closes the window.
Window {
    visible: false
    color: "transparent"
    LayerShell.Window.scope: "magpie-window-dismiss"
    LayerShell.Window.layer: LayerShell.Window.LayerTop
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    MouseArea { anchors.fill: parent; acceptedButtons: Qt.AllButtons; onPressed: ui.do("leave") }
}
