import QtQuick

Item {
    id: root
    property var stage: null
    readonly property real dpr: stage ? stage.dpr : 1
    property alias frame: frame
    readonly property rect box: Qt.rect(frame.x, frame.y, frame.width, frame.height)
    readonly property rect hole: box
    readonly property bool holed: true
    Image { id: frame; x: board.x / root.dpr; y: board.y / root.dpr; width: board.w / root.dpr; height: board.h / root.dpr; source: board.picture_; cache: false; smooth: false }
}
