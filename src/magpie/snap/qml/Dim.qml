import QtQuick

Item {
    id: root
    property bool shade: false
    property bool holed: false
    property rect hole: Qt.rect(0, 0, 0, 0)
    Rectangle { anchors.fill: parent; color: "black"; opacity: root.shade ? 0.54 : 0; Behavior on opacity { NumberAnimation { duration: ui.motion ? 110 : 0 } } }
}
