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
    readonly property bool up: wanted || note !== ""
    readonly property bool moving: opacity > 0.01
    readonly property var colours: tools.palette()
    readonly property var styles: tools.styles()
    readonly property int colour: board.colour || 0
    radius: Kit.Theme.boxRadius
    lift: 10
    width: note !== "" ? line.implicitWidth + 28 : parts.implicitWidth + 8
    height: 40
    Behavior on width { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }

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
        default property alias inside: cells.data
        readonly property real full: cells.implicitWidth + (first ? 0 : 12)
        implicitWidth: on ? full : 0
        height: 32
        visible: width > 0.5
        opacity: on ? 1 : 0
        clip: true
        Behavior on implicitWidth { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutCubic } }
        Behavior on opacity { enabled: root.moving; NumberAnimation { duration: Kit.Theme.normal } }
        width: implicitWidth
        Rectangle { visible: !part.first; x: Math.round(5.5 * root.dpr) / root.dpr; y: 8; width: 1 / root.dpr; height: 16; color: Kit.Theme.clear(Kit.Theme.c.text, 0.14) }
        Row { id: cells; x: part.first ? 0 : 12 }
    }

    Row {
        id: parts
        x: 4; y: 4
        visible: root.note === ""
        Part {
            objectName: "styles"
            first: true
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
                        hint: style.modelData.label; key: root.kinds.style ? (root.subject === "ellipse" ? "O" : "A") : ""
                        onClicked: board.setStyle(style.modelData.id)
                    }
                    Rectangle { x: 2; y: 2; width: 40; height: 28; radius: 6; visible: root.colour === 8; color: Qt.rgba(1, 1, 1, 0.5) }
                    Image {
                        x: 2; y: 2; width: 40; height: 28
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
                        border.width: 2; border.color: Kit.Theme.c.text
                        opacity: swatch.on ? 1 : 0; scale: swatch.on ? 1 : 0.7
                        Behavior on opacity { NumberAnimation { duration: Kit.Theme.quick } }
                        Behavior on scale { NumberAnimation { duration: Kit.Theme.normal; easing.type: Easing.OutBack } }
                    }
                    Rectangle {
                        anchors.centerIn: parent; width: 16; height: 16; radius: 8; color: swatch.modelData
                        scale: pick.containsMouse && !swatch.on ? 1.15 : 1
                        border.width: swatch.index >= 7 ? 1 : 0; border.color: Kit.Theme.clear(Kit.Theme.c.soft, 0.7)
                        Behavior on scale { NumberAnimation { duration: Kit.Theme.quick } }
                    }
                    MouseArea {
                        id: pick
                        anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                        onContainsMouseChanged: if (typeof tips !== "undefined") containsMouse ? tips.show(swatch, "Colour", "" + (swatch.index + 1), "top") : tips.hide(swatch)
                        onClicked: board.setColour(swatch.index)
                    }
                }
            }
        }
        Part {
            objectName: "sizes"
            on: root.kinds.size === true
            first: root.kinds.style !== true && root.kinds.colour !== true
            Repeater {
                model: [5, 7, 10, 14]
                Item {
                    id: dot
                    objectName: "size-" + index
                    required property int modelData
                    required property int index
                    width: 28; height: 32
                    ToolButton {
                        id: hit
                        anchors.fill: parent; radius: Kit.Theme.tileRadius
                        on: (board.size === undefined ? 1 : board.size) === dot.index
                        hint: "Size"; key: "[ ]"
                        onClicked: board.setSize(dot.index)
                    }
                    Rectangle { anchors.centerIn: parent; width: dot.modelData; height: width; radius: width / 2; color: hit.tint; antialiasing: true }
                }
            }
        }
        Part {
            objectName: "fill"
            on: root.kinds.fill === true
            ToolButton {
                objectName: "filled"
                width: 32; height: 32; radius: Kit.Theme.tileRadius
                icon: "fill"; hint: "Filled"; key: "F"
                on: board.fill === true
                onClicked: board.setFill(!board.fill)
            }
        }
    }
    Kit.Label { id: line; visible: root.note !== ""; x: 14; anchors.verticalCenter: parent.verticalCenter; text: root.note; font.pixelSize: Kit.Theme.small; color: Kit.Theme.c.danger }
}
