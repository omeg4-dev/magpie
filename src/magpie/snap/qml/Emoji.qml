import QtQuick
import QtQuick.Window
import "../../window/qml" as Kit

// The emoji picker. The cursor is in the search field the whole time; arrows walk the grid, Enter takes, Esc closes only this.
ToolsSurface {
    id: root
    readonly property var emojis: tools.emojis
    readonly property bool open: tools.popup === "emoji"
    property int now: 0                          // the one Enter takes
    property var down: ({})                      // keys whose press was here: their release acts
    width: 484; height: 436

    function focusSearch() { if (open && visible) input.forceActiveFocus() }
    onVisibleChanged: focusSearch()
    onOpenChanged: {
        if (open) { input.text = ""; now = 0; down = ({}); glide.stop(); grid.positionViewAtBeginning(); focusSearch() }
        else {
            hush()                                   // Enter closes the picker under a resting pointer: nothing leaves, nobody hides it
            if (input.activeFocus && Window.window && Window.window.takeKeys) Window.window.takeKeys()
        }
    }
    function move(by) {
        if (grid.count === 0) return
        now = Math.max(0, Math.min(grid.count - 1, now + by))
        glide.stop(); grid.positionViewAtIndex(now, GridView.Contain)
    }
    function scroll(by) {
        const low = grid.originY, high = low + Math.max(0, grid.contentHeight - grid.height)
        glide.from = grid.contentY
        glide.to = Math.max(low, Math.min(high, (glide.running ? glide.to : grid.contentY) + by))
        glide.restart()
    }
    function tip(item, on, text) { if (typeof tips !== "undefined") on && open ? tips.show(item, text, "", "top") : tips.hide(item) }
    // Whichever cell it was: they are used again for other emoji while the pointer rests.
    function hush() { if (typeof tips !== "undefined" && tips.over) tips.hide(tips.over) }

    Rectangle {
        x: 12; y: 12; width: 460; height: 32; radius: Kit.Theme.tileRadius; color: Kit.Theme.c.well
        Row {
            x: 2; y: 2
            Repeater {
                model: root.emojis.platformList
                Item {
                    id: chip
                    objectName: "platform-" + modelData.id
                    required property var modelData
                    readonly property bool on: root.emojis.platformId === modelData.id
                    width: 456 / Math.max(1, root.emojis.platformList.length); height: 28
                    Rectangle { anchors.fill: parent; radius: Kit.Theme.tileRadius; color: chip.on ? Kit.Theme.c.chosen : Kit.Theme.c.raised; visible: chip.on || chipArea.containsMouse }
                    Kit.Label { anchors.centerIn: parent; text: chip.modelData.label; font.pixelSize: Kit.Theme.small; color: chip.on ? Kit.Theme.c.accent : chipArea.containsMouse ? Kit.Theme.c.text : Kit.Theme.c.soft }
                    MouseArea { id: chipArea; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: { root.emojis.pickPlatform(chip.modelData.id); root.now = 0 } }
                }
            }
        }
    }
    Rectangle {
        x: 12; y: 52; width: 460; height: 44; radius: Kit.Theme.boxRadius; color: Kit.Theme.c.well
        Kit.Icon { x: 12; anchors.verticalCenter: parent.verticalCenter; name: "search"; size: 20; tint: input.text ? Kit.Theme.c.accent : Kit.Theme.c.soft }
        TextInput {
            id: input
            objectName: "emojiSearch"
            x: 42; width: parent.width - 54; anchors.verticalCenter: parent.verticalCenter
            clip: true; selectByMouse: true
            color: Kit.Theme.c.text; selectionColor: Kit.Theme.c.mark; selectedTextColor: Kit.Theme.c.onMark
            font.family: Kit.Theme.sans; font.pixelSize: Kit.Theme.body; font.weight: ui.weight
            cursorDelegate: Rectangle { width: 2; color: Kit.Theme.c.accent; visible: input.cursorVisible }
            onTextChanged: { root.hush(); root.now = 0; glide.stop(); root.emojis.search(text); grid.positionViewAtBeginning() }
            Kit.Label { x: 3; anchors.verticalCenter: parent.verticalCenter; visible: !input.text; text: "Search emoji"; color: Kit.Theme.c.soft }
            Keys.onPressed: (e) => {
                const by = e.key === Qt.Key_Left ? -1 : e.key === Qt.Key_Right ? 1 : e.key === Qt.Key_Up ? -10 : e.key === Qt.Key_Down ? 10
                         : e.key === Qt.Key_PageUp ? -60 : e.key === Qt.Key_PageDown ? 60 : 0
                if (by !== 0) { root.move(by); e.accepted = true }
                else if (e.key === Qt.Key_Escape || e.key === Qt.Key_Return || e.key === Qt.Key_Enter) { root.down[e.key] = true; e.accepted = true }
                else if (e.key === Qt.Key_Tab || e.key === Qt.Key_Backtab) e.accepted = true
            }
            Keys.onReleased: (e) => {
                if (e.key !== Qt.Key_Escape && e.key !== Qt.Key_Return && e.key !== Qt.Key_Enter) return
                e.accepted = true
                if (e.isAutoRepeat || !root.down[e.key]) return
                delete root.down[e.key]
                if (e.key === Qt.Key_Escape) tools.closePopup()
                else root.emojis.choose(root.now)
            }
        }
    }
    Row {
        x: 12; y: 104
        Repeater {
            model: root.emojis.groupList
            Item {
                id: group
                objectName: "group-" + index
                required property var modelData
                required property int index
                readonly property bool on: root.emojis.groupName === modelData.name
                width: 46; height: 36
                Rectangle { anchors.fill: parent; radius: Kit.Theme.boxRadius - 2; color: group.on ? Kit.Theme.c.chosen : Kit.Theme.c.raised; visible: group.on || groupArea.containsMouse }
                Image {
                    anchors.centerIn: parent; width: 24; height: 24; smooth: true; mipmap: true; cache: false
                    source: (root.emojis.stamp, root.open ? root.emojis.thumb(group.modelData.char) : source)
                    opacity: group.on || groupArea.containsMouse ? 1 : 0.9
                }
                MouseArea {
                    id: groupArea
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onContainsMouseChanged: root.tip(group, containsMouse, group.modelData.tip)
                    onClicked: { input.text = ""; root.now = 0; root.emojis.pickGroup(group.modelData.name); glide.stop(); grid.positionViewAtBeginning() }
                }
            }
        }
    }
    GridView {
        id: grid
        objectName: "emojiGrid"
        x: 12; y: 148; width: 460; height: root.height - y - 12
        cellWidth: 46; cellHeight: 46
        clip: true; interactive: false; reuseItems: true; cacheBuffer: 184
        model: root.emojis.chars
        delegate: Item {
            id: cell
            required property string modelData
            required property int index
            width: 46; height: 46
            Rectangle {
                anchors.fill: parent; anchors.margins: 2; radius: Kit.Theme.boxRadius - 2
                color: root.now === cell.index ? Kit.Theme.c.chosen : Kit.Theme.c.raised
                visible: root.now === cell.index || cellArea.containsMouse
            }
            Image {
                anchors.centerIn: parent; width: 32; height: 32; smooth: true; mipmap: true; cache: false
                source: (root.emojis.stamp, root.emojis.thumb(cell.modelData))
                scale: cellArea.pressed ? 0.88 : cellArea.containsMouse ? 1.12 : 1
                Behavior on scale { NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
            }
            MouseArea {
                id: cellArea
                anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                onContainsMouseChanged: root.tip(cell, containsMouse, root.emojis.nameOf(cell.modelData))
                onClicked: { root.tip(cell, false, ""); root.emojis.choose(cell.index) }
            }
        }
        NumberAnimation { id: glide; target: grid; property: "contentY"; duration: Kit.Theme.slow; easing.type: Easing.OutCubic }
    }
    // A wheel notch glides, a finger on a touchpad moves the grid itself. Wayland gives a wheel pixels too, so whole notches tell them apart.
    MouseArea {
        anchors.fill: grid
        acceptedButtons: Qt.NoButton
        onWheel: (w) => {
            if (w.pixelDelta.y !== 0 && w.angleDelta.y % 120 !== 0) {
                glide.stop(); grid.contentY = Math.max(grid.originY, Math.min(grid.originY + Math.max(0, grid.contentHeight - grid.height), grid.contentY - w.pixelDelta.y))
            } else root.scroll(-w.angleDelta.y / 120 * 92)
        }
    }
    Kit.Label { anchors.horizontalCenter: parent.horizontalCenter; y: 220; visible: grid.count === 0; text: root.emojis.groupName === "recent" ? "Nothing used yet" : "Nothing matches"; color: Kit.Theme.c.soft }
}
