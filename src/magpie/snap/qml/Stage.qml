import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell

// One monitor, frozen. Python says what it shows and when it takes input; the parts inside are described in CONTRACT.md.
Window {
    id: stage
    property int index: 0
    property string name: ""
    property real dpr: 1
    property string picture: ""
    property bool keys: false
    property bool arrived: false        // the untouched screen has been on the monitor
    property bool active: false         // the picture is edited here
    property bool leaving: false        // the desktop is free again, the rest fades out
    property bool dropped: false        // Esc: the cut-out goes too, instead of flying
    property alias holder: holder
    readonly property bool choosing: snap.phase === "choose"
    readonly property var view: active && holder.children.length ? holder.children[0].view : null

    function takeKeys() { scope.forceActiveFocus() }

    visible: false
    color: "transparent"
    LayerShell.Window.scope: "magpie-snap"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: stage.keys ? LayerShell.Window.KeyboardInteractivityExclusive : LayerShell.Window.KeyboardInteractivityNone
    onClosing: (close) => { close.accepted = false }

    Item {
        id: scope
        anchors.fill: parent
        focus: true
        Keys.onPressed: (e) => { e.accepted = snap.key(stage.index, e.key, e.text, e.modifiers, true, e.isAutoRepeat) }
        Keys.onReleased: (e) => { e.accepted = snap.key(stage.index, e.key, e.text, e.modifiers, false, e.isAutoRepeat) }

        // The frozen screen: one of its pixels is one of the monitor's. It goes at once when the desktop is free again.
        Image {
            anchors.fill: parent
            source: stage.picture
            visible: stage.picture !== "" && !stage.leaving
            cache: false; smooth: false; asynchronous: false
        }
        Dim {
            anchors.fill: parent
            shade: stage.arrived && !stage.leaving && stage.picture !== ""
            holed: stage.choosing ? choice.holed : (stage.view ? stage.view.holed : false)
            hole: stage.choosing ? choice.hole : (stage.view ? stage.view.hole : Qt.rect(0, 0, 0, 0))
        }
        Choose {
            id: choice
            anchors.fill: parent
            stage: stage
            index: stage.index
            visible: stage.choosing && stage.picture !== ""
        }
        Item {
            id: holder; objectName: "holder"
            anchors.fill: parent
            visible: stage.active
            opacity: stage.dropped ? 0 : 1
            Behavior on opacity { enabled: stage.dropped && ui.motion; NumberAnimation { duration: 90 } }
        }
    }
}
