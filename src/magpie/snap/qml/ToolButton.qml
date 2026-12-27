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
    property color tint: root.on ? Kit.Theme.c.accent : root.live && area.containsMouse ? Kit.Theme.c.text : Kit.Theme.c.soft
    property int size: 20
    property int radius: Kit.Theme.boxRadius
    property int pad: 8                         // from the button to the edge of its surface: the tooltip keeps clear of that edge
    property bool hang: false                   // the tooltip goes below: the bar is above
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
        scale: root.live && area.pressed ? 0.9 : 1
        Behavior on scale { NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
        Kit.Icon {
            visible: root.icon !== ""
            x: Math.round((root.width - width) / 2 * Kit.Theme.dpr) / Kit.Theme.dpr; y: Math.round((root.height - height) / 2 * Kit.Theme.dpr) / Kit.Theme.dpr
            name: root.icon; size: root.size; tint: root.tint
        }
        Kit.Label {
            visible: root.label !== ""; anchors.centerIn: parent; text: root.label
            font.pixelSize: Kit.Theme.small; font.weight: Font.DemiBold; color: root.tint
        }
    }
    // The tooltip stands 8 above what it is given (32 high), so these two leave 8 between it and the surface, above or below.
    Item { id: above; width: root.width; y: -root.pad }
    Item { id: under; width: root.width; y: root.height + root.pad + 48 }
    function tell(on) {
        if (typeof tips === "undefined") return
        if (!on) { tips.hide(under); tips.hide(above); return }
        const low = root.hang || root.mapToItem(null, 0, 0).y < root.pad + 48
        tips.show(low ? under : above, root.hint, root.key, "top")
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
