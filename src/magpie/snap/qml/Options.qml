import QtQuick
import "../../window/qml" as Kit

// The thinner strip: how the tool in hand, or the selected mark, draws. Its parts grow and shrink in place as the tool changes.
ToolsSurface {
    id: root
    property real dpr: 1
    property string subject: "select"
    property var kinds: ({})                    // which parts show; kept while the strip fades out
    property bool wanted: false
    property string note: ""                    // one short line instead of options
    property bool hang: false                   // tooltips below the strip: the bar is above it
    readonly property bool up: wanted || note !== ""
    readonly property bool moving: opacity > 0.01
    readonly property var colours: tools.palette()
    readonly property var styles: tools.styles()
    readonly property int colour: board.colour || 0
    radius: Kit.Theme.boxRadius
    lift: 10
    // The gaps are measured from what is seen, not from the cells: each kind of cell has its own empty rim.
    readonly property real gap: 12              // from a divider, or an end of the strip, to the nearest ink
    readonly property var rim: ({ style: 6, colour: 4, size: 8, fill: 8 })
    readonly property real head: gap - (kinds.style ? rim.style : kinds.colour ? rim.colour : rim.size)
    readonly property real tail: gap - (kinds.fill ? rim.fill : kinds.size ? rim.size : kinds.colour ? rim.colour : rim.style)
    width: note !== "" ? line.implicitWidth + 28 : parts.implicitWidth + head + tail
    height: 40
    Behavior on width { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }

    function whole(v) { return Math.round(v * dpr) / dpr }
    function sync() {
        const found = tools.shows(subject)
        wanted = found.any === true
        if (wanted) kinds = found
    }
    onSubjectChanged: sync()
    Component.onCompleted: sync()

    component Part: Item {
        id: part
        property bool on: false
        property bool first: false
        property real own: 0                    // the empty rim of these cells, and of the ones before the divider
        property real before: 0
        default property alias inside: cells.data
        readonly property real line: root.whole(root.gap - before)
        readonly property real lead: first ? 0 : root.whole(line + 1 / root.dpr + root.gap - own)
        readonly property real full: cells.implicitWidth + lead
        implicitWidth: on ? full : 0
        height: 32
        visible: width > 0.5
        opacity: on ? 1 : 0
        clip: true
        Behavior on implicitWidth { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
        Behavior on opacity { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal } }
        width: implicitWidth
        Rectangle { visible: !part.first; x: part.line; y: 8; width: 1 / root.dpr; height: 16; color: Kit.Theme.clear(Kit.Theme.c.text, 0.14) }
        Row { id: cells; x: part.lead }
    }

    Row {
        id: parts
        x: root.whole(root.head); y: 4
        visible: root.note === ""
        Part {
            objectName: "styles"
            first: true
            own: root.rim.style
            on: root.kinds.style === true
            Repeater {
                model: root.styles
                Item {
                    id: style
                    objectName: "style-" + modelData.id
                    required property var modelData
                    required property int index
                    width: 44; height: 32
                    ToolButton {
                        anchors.fill: parent; radius: Kit.Theme.tileRadius
                        on: board.style === style.modelData.id
                        pad: 4; hang: root.hang
                        hint: style.modelData.label; key: root.kinds.style ? (root.subject === "ellipse" ? "O" : "A") : ""
                        onClicked: board.setStyle(style.modelData.id)
                    }
                    // Black on a dark strip and white on a light one would not be seen: something in between lies under them.
                    Rectangle {
                        x: 4; y: 4; width: 36; height: 24; radius: 6
                        visible: root.colour === (Kit.Theme.c.dark ? 8 : 7)
                        color: Kit.Theme.c.dark ? Qt.rgba(1, 1, 1, 0.3) : Qt.rgba(0, 0, 0, 0.38)
                    }
                    Image {
                        x: root.whole(2); y: root.whole(2); width: 40; height: 28
                        cache: false; smooth: true
                        readonly property var all: root.kinds.style ? tools.previews(root.subject === "ellipse" ? "ellipse" : "arrow", root.colour, root.dpr) : []
                        source: all.length > style.index ? all[style.index] : source
                    }
                }
            }
        }
        Part {
            objectName: "colours"
            first: root.kinds.style !== true
            own: root.rim.colour
            before: root.rim.style
            on: root.kinds.colour === true
            Repeater {
                model: root.colours
                Item {
                    id: swatch
                    objectName: "colour-" + index
                    required property string modelData
                    required property int index
                    readonly property bool on: root.colour === index
                    width: 24; height: 32
                    Rectangle {
                        anchors.centerIn: parent; width: 24; height: 24; radius: 12; color: "transparent"
                        border.width: root.whole(2); border.color: Kit.Theme.c.text
                        opacity: swatch.on ? 1 : 0; scale: swatch.on ? 1 : 0.7
                        Behavior on opacity { NumberAnimation { duration: Kit.Theme.quick } }
                        Behavior on scale { NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutBack } }
                    }
                    Rectangle {
                        anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: swatch.modelData
                        scale: pick.containsMouse && !swatch.on ? 1.15 : 1
                        border.width: swatch.index >= 7 ? 1 / root.dpr : 0; border.color: Kit.Theme.clear(Kit.Theme.c.soft, 0.7)
                        Behavior on scale { NumberAnimation { duration: Kit.Theme.quick } }
                    }
                    // As in ToolButton: the tooltip keeps 8 clear of the strip, and goes to the side away from the bar.
                    Item { id: above; width: swatch.width; y: -4 }
                    Item { id: under; width: swatch.width; y: swatch.height + 52 }
                    MouseArea {
                        id: pick
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onContainsMouseChanged: {
                            if (typeof tips === "undefined") return
                            if (containsMouse) tips.show(root.hang ? under : above, "Colour", "" + (swatch.index + 1), "top")
                            else { tips.hide(above); tips.hide(under) }
                        }
                        onClicked: board.setColour(swatch.index)
                    }
                }
            }
        }
        Part {
            objectName: "sizes"
            on: root.kinds.size === true
            first: root.kinds.style !== true && root.kinds.colour !== true
            own: root.rim.size
            before: root.kinds.colour === true ? root.rim.colour : root.rim.style
            Repeater {
                model: [5, 7, 10, 14]
                Item {
                    id: dot
                    objectName: "size-" + index
                    required property int modelData
                    required property int index
                    width: modelData + 2 * root.rim.size; height: 32     // as wide as its dot: the dots stand evenly
                    ToolButton {
                        id: hit
                        anchors.fill: parent; radius: Kit.Theme.tileRadius
                        on: (board.size === undefined ? 1 : board.size) === dot.index
                        pad: 4; hang: root.hang
                        hint: "Size"; key: "[ ]"
                        onClicked: board.setSize(dot.index)
                    }
                    // Not centerIn: that rounds to whole logical pixels, which are no whole screen pixels at 1.25.
                    Rectangle {
                        width: root.whole(dot.modelData); height: width; radius: width / 2; color: hit.tint; antialiasing: true
                        x: root.whole((dot.width - width) / 2); y: root.whole((dot.height - height) / 2)
                    }
                }
            }
        }
        Part {
            objectName: "fill"
            on: root.kinds.fill === true
            own: root.rim.fill
            before: root.kinds.size === true ? root.rim.size : root.rim.colour
            ToolButton {
                objectName: "filled"
                width: 32; height: 32; radius: Kit.Theme.tileRadius
                icon: "fill"; hint: "Filled"; key: "F"
                pad: 4; hang: root.hang
                on: board.fill === true
                onClicked: board.setFill(!board.fill)
            }
        }
    }
    Kit.Label { id: line; visible: root.note !== ""; x: 14; anchors.verticalCenter: parent.verticalCenter; text: root.note; font.pixelSize: Kit.Theme.small; color: Kit.Theme.c.danger }
}
