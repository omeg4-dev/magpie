import QtQuick
import QtQuick.Window

// A picture in a window of its own, to keep beside something. Pull it anywhere; Escape or a right click closes it.
Window {
    id: pop
    property string picture: ""
    color: "transparent"
    flags: Qt.FramelessWindowHint
    Image { anchors.fill: parent; source: pop.picture; cache: false; fillMode: Image.PreserveAspectFit; focus: true; Keys.onReleased: (e) => { if (e.key === Qt.Key_Escape) pop.close() } }
    DragHandler { target: null; onActiveChanged: if (active) pop.startSystemMove() }
    TapHandler { acceptedButtons: Qt.RightButton; onTapped: pop.close() }
}
