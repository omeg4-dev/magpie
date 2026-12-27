import QtQuick
import QtQuick.Window
import "../../window/qml" as Kit

// The bar next to the cut-out, its strip of options and what opens from it. `view.box` is the visible picture; the bar goes below it,
// above it or inside it, glides after it, and steps aside while something is drawn under it.
Item {
    id: root
    objectName: "tools"
    property var stage: null
    property var view: null
    anchors.fill: parent

    readonly property real dpr: stage ? stage.dpr : 1
    readonly property rect box: view ? view.box : Qt.rect(0, 0, 0, 0)
    readonly property var spot: tools.place(box, Math.max(1, width), Math.max(1, height), bar.wide, bar.height, strip.height)
    readonly property string tool: board.tool || "select"
    readonly property string subject: board.subject || tool
    readonly property var moreTools: ["line", "highlighter", "badge", "pixelate", "redact"]
    readonly property var up: tools.upInfo(board.picW || 0, board.picH || 0)
    function snapped(v) { return Math.round(v * dpr) / dpr }

    // -- where ------------------------------------------------------------------------------------------------------------

    property bool settled: false                // false while a new screenshot finds its place: no gliding from the last one
    property real middle: spot.x + bar.wide / 2
    property real top_: spot.y
    property real over: spot.over ? 1 : 0       // the strip above the bar
    Behavior on middle { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
    Behavior on top_ { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
    Behavior on over { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }

    // Up to 1 as the bar comes out of the edge. It does not begin at 0: the first frame after letting go would show nothing.
    property real shown: 1
    readonly property real slide: (spot.side === "below" ? -14 : 14) * (1 - shown)
    NumberAnimation { id: entrance; target: root; property: "shown"; from: 0.2; to: 1; duration: Kit.Theme.normal; easing.type: Easing.OutBack; easing.overshoot: 1.2 }
    Timer { id: settle; interval: 60; onTriggered: root.settled = true }

    property bool history: false                // undo, redo and delete have had something to do: their room stays
    readonly property bool past: board.canUndo === true || board.canRedo === true || board.canDelete === true
    onPastChanged: if (past) history = true

    // Saved or closed: the desktop is free again, so the tools go at once and do not wait for the picture to land.
    property real gone: 0
    NumberAnimation { id: farewell; target: root; property: "gone"; to: 1; duration: 90; easing.type: Easing.OutCubic }

    function arrive() {
        settled = false
        farewell.stop()
        gone = 0
        history = past
        ducked = false
        entrance.restart()
        settle.restart()
    }
    Connections { target: tools; function onAppeared() { root.arrive() } }
    // The cut-out goes away between two screenshots, and its place with it. Nothing may glide there, or back from there.
    Connections {
        target: snap
        function onPhaseChanged() {
            if (snap.phase === "edit") return
            settle.stop()
            root.settled = false
            if (ui.motion && snap.phase === "leave") farewell.restart()
            else { farewell.stop(); root.gone = 1 }
        }
    }

    // -- out of the way while drawing -------------------------------------------------------------------------------------

    property bool ducked: false
    function near(p) {
        const reach = 36
        const hit = (item) => p.x > item.x - reach && p.x < item.x + item.width + reach && p.y > item.y - reach && p.y < item.y + item.height + reach
        return hit(bar) || (strip.up && hit(strip))
    }
    function duck() {
        if (board.drawing !== true || !pen.active) ducked = false
        else ducked = near(pen.point.position)
    }
    PointHandler { id: pen; target: null; acceptedButtons: Qt.LeftButton; onPointChanged: root.duck(); onActiveChanged: root.duck() }
    readonly property bool drawing: board.drawing === true
    onDrawingChanged: duck()

    // -- outside a popup closes it -----------------------------------------------------------------------------------------

    MouseArea {
        anchors.fill: parent
        visible: tools.popup !== ""
        acceptedButtons: Qt.AllButtons
        onPressed: tools.closePopup()
    }

    // -- the bar ------------------------------------------------------------------------------------------------------------

    Item {
        id: all
        objectName: "all"
        anchors.fill: parent
        enabled: !root.ducked
        property real aside: root.ducked ? 0.25 : 1
        Behavior on aside { enabled: root.settled; NumberAnimation { duration: Kit.Theme.quick } }
        opacity: aside * Math.min(1, root.shown * 1.4) * (1 - root.gone)

        Options {
            id: strip
            objectName: "strip"
            dpr: root.dpr
            subject: root.subject
            hang: root.over < 0.5 && root.spot.side === "below"
            note: tools.upState === "error" ? tools.upError : ""
            property real come: up ? 1 : 0
            Behavior on come { enabled: root.settled; NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
            readonly property real under: bar.y + bar.height + 6 - (1 - come) * 6
            readonly property real above: bar.y - height - 6 + (1 - come) * 6
            x: root.snapped(Math.max(12, Math.min(root.width - width - 12, bar.x + (bar.width - width) / 2)))
            y: root.snapped(under + (above - under) * root.over)
            opacity: come
            visible: come > 0.01
            enabled: up
        }

        ToolsSurface {
            id: bar
            objectName: "bar"
            readonly property real wide: width
            width: row.implicitWidth + 16
            height: 52
            x: root.snapped(root.middle - width / 2)
            y: root.snapped(root.top_ + root.slide)

            // The row puts 4 on both sides. An icon brings its own room with it; a filled box (the upscale well, Save) does not.
            component Divider: Item {
                property real before: 2
                property real after: 2
                width: before + after + 1 / root.dpr; height: 36
                Rectangle { x: root.snapped(parent.before); y: 8; width: 1 / root.dpr; height: 20; color: Kit.Theme.clear(Kit.Theme.c.text, 0.14) }
            }
            component Tool: ToolButton {
                property string name: ""
                objectName: "tool-" + name
                on: root.tool === name
                onClicked: { tools.closePopup(); board.setTool(root.tool === name ? "select" : name) }
            }
            // A part of the bar that comes and goes without a jump.
            component Room: Item {
                property bool open: false
                default property alias inside: cells.data
                height: 36
                width: open ? cells.implicitWidth : 0
                visible: width > 0.5
                opacity: open ? 1 : 0
                clip: true
                Behavior on width { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
                Behavior on opacity { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal } }
                Row { id: cells; spacing: 4 }
            }

            Row {
                id: row
                x: 8; y: 8; spacing: 4
                Tool { name: "arrow"; icon: "arrow"; hint: "Arrow"; key: "A" }
                Tool { name: "ellipse"; icon: "circle"; hint: "Circle"; key: "O" }
                Tool { name: "rect"; icon: "box"; hint: "Box"; key: "R" }
                Tool { name: "pen"; icon: "pen"; hint: "Pen"; key: "P" }
                Tool { name: "text"; icon: "type"; hint: "Text"; key: "T" }
                Tool { name: "blur"; icon: "blur"; hint: "Blur"; key: "B" }
                Tool { name: "crop"; icon: "crop"; hint: "Crop: Enter applies, Esc drops"; key: "C" }
                ToolButton {
                    id: emojiButton
                    objectName: "tool-emoji"
                    icon: "emoji"; hint: "Emoji"; key: "E"
                    on: tools.popup === "emoji"
                    onClicked: tools.openEmoji()
                }
                ToolButton {
                    id: moreButton
                    objectName: "tool-more"
                    readonly property bool holds: root.moreTools.indexOf(root.tool) >= 0
                    icon: holds ? root.tool : "more"
                    hint: "More tools"
                    on: holds || tools.popup === "more"
                    onClicked: holds ? board.setTool("select") : tools.openMore()
                }
                Room {
                    objectName: "history"
                    open: root.history
                    Divider {}
                    ToolButton { objectName: "undo"; icon: "undo"; hint: "Undo"; key: "Ctrl+Z"; live: board.canUndo === true; onClicked: board.undo() }
                    ToolButton { objectName: "redo"; icon: "redo"; hint: "Redo"; key: "Ctrl+Shift+Z"; live: board.canRedo === true; onClicked: board.redo() }
                    ToolButton { objectName: "delete"; icon: "trash"; hint: "Delete selected"; key: "Del"; live: board.canDelete === true; onClicked: board.remove() }
                }
                Divider { visible: upscaling.visible; after: 8 }
                Rectangle {
                    id: upscaling
                    objectName: "upscaling"
                    readonly property bool busy: tools.upState === "busy"
                    visible: tools.upAvailable
                    width: 104; height: 36; radius: Kit.Theme.boxRadius
                    color: root.up.suggest && !busy ? Kit.Theme.clear(Kit.Theme.c.accent, 0.16) : Kit.Theme.c.well
                    Row {
                        visible: !upscaling.busy
                        x: 4
                        Item {
                            width: 24; height: 36
                            Kit.Icon { x: root.snapped((parent.width - width) / 2); y: root.snapped((parent.height - height) / 2); name: "sparkle"; size: 16; tint: root.up.suggest ? Kit.Theme.c.accent : Kit.Theme.c.soft }
                        }
                        Repeater {
                            model: [2, 4]
                            ToolButton {
                                required property int modelData
                                objectName: "up" + modelData
                                y: 4; width: 36; height: 28; radius: Kit.Theme.tileRadius; pad: 12
                                label: modelData + "×"
                                live: modelData === 2 ? root.up.fits2 === true : root.up.fits4 === true
                                tint: hovered ? Kit.Theme.c.text : root.up.suggest ? Kit.Theme.c.accent : Kit.Theme.c.soft
                                hint: !live ? "Too large to upscale" : (root.up.suggest ? "Small picture: upscale " : "AI upscale ") + modelData + "×"
                                key: modelData === 2 ? "U" : "Shift+U"
                                onClicked: { tools.closePopup(); tools.upscale(modelData) }
                            }
                        }
                    }
                    Item {
                        visible: upscaling.busy
                        anchors.fill: parent
                        Rectangle {
                            x: 4; y: 4; height: 28; radius: Kit.Theme.tileRadius
                            width: Math.max(2 * radius, 96 * tools.upProgress / 100)
                            color: Kit.Theme.clear(Kit.Theme.c.accent, 0.28)
                            Behavior on width { NumberAnimation { duration: Kit.Theme.slow } }
                        }
                        Kit.Label { anchors.centerIn: parent; objectName: "percent"; text: tools.upProgress + " %"; font.pixelSize: Kit.Theme.small; color: Kit.Theme.c.text }
                    }
                }
                Room {
                    objectName: "zoomRoom"
                    open: board.zoom !== undefined && Math.round(board.zoom) !== 100
                    ToolButton {
                        objectName: "zoom"
                        width: 60
                        property int last: 100
                        readonly property int now: board.zoom === undefined ? 100 : Math.round(board.zoom)
                        onNowChanged: if (now !== 100) last = now
                        label: (now !== 100 ? now : last) + " %"
                        hint: board.info || ""     // the size in pixels
                        key: "0 fits"
                        onClicked: board.fit()
                    }
                }
                Row {
                    visible: tools.missing
                    height: 36; spacing: 8; leftPadding: 8; rightPadding: 4
                    Kit.Icon { anchors.verticalCenter: parent.verticalCenter; name: "warning"; size: 16; tint: Kit.Theme.c.gold }
                    Kit.Label { objectName: "missing"; anchors.verticalCenter: parent.verticalCenter; text: "Drive missing, saves to Pictures"; font.pixelSize: Kit.Theme.small; color: Kit.Theme.c.text }
                }
                Divider { before: upscaling.visible && board.zoom !== undefined && Math.round(board.zoom) === 100 && !tools.missing ? 8 : 2 }
                ToolButton { objectName: "close"; icon: "close"; hint: "Close"; key: "Esc"; onClicked: { tools.closePopup(); board.cancel() } }
                Rectangle {
                    id: save
                    objectName: "save"
                    readonly property bool waits: tools.emojis.sharpening
                    width: waits ? 172 : 88; height: 36; radius: Kit.Theme.boxRadius
                    color: press.containsMouse && !waits ? Kit.Theme.c.accentHover : Kit.Theme.c.accent
                    scale: press.pressed ? 0.96 : 1
                    Behavior on scale { NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
                    Behavior on width { enabled: root.settled; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
                    Item { id: saveAbove; width: save.width; y: -8 }
                    Item { id: saveUnder; width: save.width; y: save.height + 56 }
                    Row {
                        anchors.centerIn: parent; spacing: 8
                        Kit.Icon { visible: !save.waits; anchors.verticalCenter: parent.verticalCenter; name: "check"; size: 16; tint: Kit.Theme.c.onAccent }
                        Kit.Label {
                            anchors.verticalCenter: parent.verticalCenter
                            text: save.waits ? "Sharpening emoji…" : "Save"
                            color: Kit.Theme.c.onAccent; font.weight: Font.DemiBold; font.pixelSize: save.waits ? Kit.Theme.small : Kit.Theme.body
                        }
                    }
                    MouseArea {
                        id: press
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onContainsMouseChanged: {
                            if (typeof tips === "undefined") return
                            if (containsMouse) tips.show(save.mapToItem(null, 0, 0).y < 56 ? saveUnder : saveAbove,
                                                         tools.destination ? "Save to " + tools.destination.replace(/^\/home\/[^\/]+/, "~") : "Save", "Enter", "top")
                            else { tips.hide(saveAbove); tips.hide(saveUnder) }
                        }
                        onClicked: { tools.closePopup(); board.save() }
                    }
                }
            }
        }
    }

    // -- what opens from the bar ----------------------------------------------------------------------------------------------

    function popupX(button, w) { return snapped(Math.max(12, Math.min(width - w - 12, bar.x + row.x + button.x + (button.width - w) / 2))) }
    function popupY(h) {
        const above = bar.y - h - 10, below = bar.y + bar.height + 10
        return snapped(above >= 12 ? above : below + h <= height - 12 ? below : Math.max(12, height - h - 12))
    }
    component Popup: Item {
        property bool open: false
        property real at: 0
        property real come: open ? 1 : 0
        Behavior on come { enabled: root.settled; NumberAnimation { duration: Kit.Theme.quick; easing.type: Easing.OutCubic } }
        y: at + (at < bar.y ? 8 : -8) * (1 - come)
        opacity: come * (1 - root.gone)
        visible: come > 0.01
        enabled: open
    }
    Popup {
        objectName: "morePopup"
        open: tools.popup === "more"
        width: more.width; height: more.height
        x: root.popupX(moreButton, width)
        at: root.popupY(height)
        ToolsMore { id: more }
    }
    Popup {
        objectName: "emojiPopup"
        open: tools.popup === "emoji"
        width: picker.width; height: picker.height
        x: root.popupX(emojiButton, width)
        at: root.popupY(height)
        Emoji { id: picker }
    }
}
