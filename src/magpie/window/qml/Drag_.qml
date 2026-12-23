import QtQuick

// A picture pulled out of the window. From here on the desktop has the drag.
DragHandler {
    property int at: -1
    property bool when: false
    property string key: ""
    enabled: when
    target: null
    dragThreshold: 10
    acceptedDevices: PointerDevice.Mouse
    onActiveChanged: if (active) ui.drag(at, key)
}
