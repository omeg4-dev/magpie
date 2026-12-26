import QtQuick

Item {
    id: root
    property var stage: null
    property int index: 0
    property bool holed: false
    property rect hole: Qt.rect(0, 0, 0, 0)
    MouseArea { id: m; anchors.fill: parent; property point from; onPressed: (e) => from = Qt.point(e.x, e.y); onReleased: (e) => choose.take(root.index, from.x, from.y, e.x, e.y) }
}
