import QtQuick

// A round handle.
Rectangle {
    width: 13; height: 13; radius: 6.5
    color: "white"
    border.width: 1; border.color: Qt.rgba(0, 0, 0, 0.45)
    Rectangle { anchors.centerIn: parent; width: 6; height: 6; radius: 3; color: "#212121" }
}
