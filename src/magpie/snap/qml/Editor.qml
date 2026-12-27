import QtQuick
import "../../window/qml" as Kit

// Picture, tools and the way into the corner. There is one of it, and it moves to the monitor that was chosen.
Item {
    id: editor
    property var stage: null
    property alias view: picture
    anchors.fill: parent

    function detach() { stage = null }

    Board { id: picture; objectName: "view"; anchors.fill: parent; stage: editor.stage }
    Tools { id: tools_; anchors.fill: parent; stage: editor.stage; view: picture }
    Flight { id: flight; objectName: "flight"; stage: editor.stage; view: picture }
    Kit.Tips { id: tips; anchors.fill: parent }
    Connections { target: snap; function onPhaseChanged() { if (snap.phase !== "edit" && tips.over) tips.hide(tips.over) } }
}
