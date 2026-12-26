import QtQuick
import "../../window/qml" as Kit

// One quiet button of the bar or its strips. It takes the pointer and never the keyboard.
Item {
    id: root
    property string icon: ""
    property string label: ""                  // instead of an icon
    property string hint: ""
    property string key: ""
    property bool on: false
    property bool live: true                   // false: faint and inert, but still in its place
    property color fill: Kit.Theme.c.chosen     // behind the button that is in hand
    property color tint: root.on ? Kit.Theme.c.accent : area.containsMouse ? Kit.Theme.c.text : Kit.Theme.c.soft
    property int size: 20
    property int radius: Kit.Theme.boxRadius
    readonly property alias hovered: area.containsMouse
    signal clicked()
    implicitWidth: 36; implicitHeight: 36
    opacity: live ? 1 : 0.32

    Rectangle {
        anchors.fill: parent; radius: root.radius
        color: root.on ? root.fill : area.pressed ? Kit.Theme.c.pressed : Kit.Theme.c.raised
        opacity: root.on || (root.live && area.containsMouse) ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: Kit.Theme.quick } }
    }
    Item {
        anchors.fill: parent
        scale: area.pressed ? 0.9 : 1
        Behavior on scale { NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
        Kit.Icon { visible: root.icon !== ""; x: (root.width - width) / 2; y: (root.height - height) / 2; name: root.icon; size: root.size; tint: root.tint }
        Kit.Label {
            visible: root.label !== ""; anchors.centerIn: parent; text: root.label
            font.pixelSize: Kit.Theme.small; font.weight: Font.DemiBold; color: root.tint
        }
    }
    // Where the tooltip hangs from when there is no room above.
    Item { id: under; width: root.width; height: 36; y: root.height + 48 }
    function tell(on) {
        if (typeof tips === "undefined") return
        if (!on) { tips.hide(under); tips.hide(root); return }
        tips.show(root.mapToItem(null, 0, 0).y < 48 ? under : root, root.hint, root.key, "top")
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: root.live ? Qt.PointingHandCursor : Qt.ArrowCursor
        onContainsMouseChanged: root.tell(containsMouse)
        onClicked: { root.tell(false); if (root.live) root.clicked() }
    }
    onVisibleChanged: if (!visible) tell(false)
}
