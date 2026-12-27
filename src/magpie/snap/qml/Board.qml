import QtQuick
import QtQuick.Window
import "../../window/qml" as Kit

// The cut-out where it was cut, and everything done on it. Python (board.py) says what there is; this shows it and passes the hand on.
Item {
    id: root
    property var stage: null
    readonly property real dpr: stage ? stage.dpr : 1
    readonly property bool here: snap.phase === "edit"
    property alias frame: frame                              // the picture and its marks and nothing else: what flies
    readonly property rect hole: Qt.rect(board.frameRect.x / dpr, board.frameRect.y / dpr, board.frameRect.width / dpr, board.frameRect.height / dpr)
    readonly property bool holed: board.openPicture && board.atHome
    readonly property rect box: {                            // what is seen of the picture
        const x = Math.max(0, hole.x), y = Math.max(0, hole.y)
        return Qt.rect(x, y, Math.max(0, Math.min(width, hole.x + hole.width) - x), Math.max(0, Math.min(height, hole.y + hole.height) - y))
    }

    onStageChanged: if (stage) board.attach(stage)
    onHereChanged: if (!here) lift.stop()

    // Whatever was done to the frame on its way out is undone for the next picture.
    function settle() {
        lift.stop()
        frame.x = Qt.binding(() => root.hole.x)
        frame.y = Qt.binding(() => root.hole.y)
        frame.width = Qt.binding(() => root.hole.width)
        frame.height = Qt.binding(() => root.hole.height)
        frame.scale = 1; frame.opacity = 1; frame.rotation = 0; frame.visible = true
    }
    Component.onCompleted: settle()
    Connections {
        target: board
        function onOpened() { root.settle(); if (ui.motion) lift.restart() }
    }

    MouseArea {
        id: hand
        anchors.fill: parent
        hoverEnabled: true
        enabled: root.here
        acceptedButtons: Qt.LeftButton | Qt.MiddleButton
        cursorShape: board.cursor
        onPressed: (m) => board.press(m.x, m.y, m.button, m.modifiers)
        onPositionChanged: (m) => board.move(m.x, m.y, m.modifiers)
        onReleased: (m) => board.release(m.x, m.y, m.modifiers)
        onCanceled: board.release(mouseX, mouseY, 0)
        onDoubleClicked: (m) => { if (m.button === Qt.LeftButton) board.doubleClick(m.x, m.y) }
        onWheel: (w) => board.wheel(w.x, w.y, w.angleDelta.x, w.angleDelta.y, w.pixelDelta.x, w.pixelDelta.y, w.modifiers)
    }
    PinchHandler {
        target: null
        enabled: root.here
        onActiveChanged: if (active) board.pinch(1, 0, 0, true)
        onActiveScaleChanged: if (active) board.pinch(activeScale, centroid.position.x, centroid.position.y, false)
    }

    Kit.Shadow {
        spread: frame.width < 56 || frame.height < 56 ? 4 : 24; radius: 4
        x: frame.x - spread; y: frame.y - spread + 6; width: frame.width + 2 * spread; height: frame.height + 2 * spread
        scale: frame.scale
        visible: root.here && board.openPicture && frame.width >= 24 && frame.height >= 24
    }

    Item {
        id: frame
        objectName: "frame"
        clip: true
        // While pulling an edge out, the newly uncovered part of the frame shows the frozen screen seamlessly behind the cut-out.
        Image {
            visible: root.here && root.stage !== null && board.pulling
            x: -board.frameRect.x / root.dpr
            y: -board.frameRect.y / root.dpr
            width: root.width; height: root.height
            source: visible ? root.stage.picture : ""
            cache: false; asynchronous: false; smooth: false
        }
        Item {
            x: (board.picRect.x - board.frameRect.x) / root.dpr
            y: (board.picRect.y - board.frameRect.y) / root.dpr
            Image {
                width: board.picRect.width / root.dpr; height: board.picRect.height / root.dpr
                source: board.pictureUrl
                cache: false; asynchronous: false
                smooth: board.scale < 1; mipmap: board.scale < 1
            }
            Repeater {
                model: board.marks
                delegate: Mark { dpr: root.dpr }
            }
        }
    }

    TextBox { anchors.fill: parent; dpr: root.dpr; visible: root.here }
    CropFrame { anchors.fill: parent; dpr: root.dpr; visible: root.here && board.cropping }
    Handles { anchors.fill: parent; dpr: root.dpr; visible: root.here; frame: root.hole }

    SequentialAnimation {
        id: lift
        NumberAnimation { target: frame; property: "scale"; from: 1; to: 1.012; duration: 70; easing.type: Easing.OutQuad }
        NumberAnimation { target: frame; property: "scale"; to: 1; duration: 90; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
    }
}
