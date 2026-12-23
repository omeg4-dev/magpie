import QtQuick

// A text of any length, laid out in stretches as they come into view.
ListView {
    id: root
    readonly property var e: ui.chosen
    property int inset: 24
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    cacheBuffer: 400
    interactive: false
    model: e.pieces || 0
    topMargin: 24; bottomMargin: 24
    header: Column {
        width: root.width; bottomPadding: root.e.site ? 10 : 0
        Label { visible: !!root.e.site; x: root.inset; width: parent.width - 2 * x; text: root.e.site || ""; font.pixelSize: Theme.heading; font.weight: Font.DemiBold }
    }
    delegate: Item {
        id: part
        required property int index
        readonly property var said: { root.e; return ui.piece(index) }
        width: root.width; height: words.height
        Label {
            id: words
            x: root.inset; width: parent.width - 2 * x
            text: part.said.text; textFormat: part.said.html ? Text.RichText : Text.PlainText
            code: root.e.mono === true
            font.pixelSize: code ? Theme.small + 0.5 : Theme.body
            color: root.e.site ? Theme.c.soft : Theme.c.text
            lineHeight: part.said.html ? 1 : code ? 1.25 : 1.3
            wrapMode: root.e.kind === "sentence" ? Text.Wrap : Text.WrapAtWordBoundaryOrAnywhere
            elide: Text.ElideNone
        }
    }
    function by_(step) {
        const top = originY - topMargin, end = Math.max(top, originY + contentHeight - height + bottomMargin)
        glide.to = Math.max(top, Math.min(end, (glide.running ? glide.to : contentY) + step)); glide.restart()
    }
    NumberAnimation { id: glide; target: root; property: "contentY"; duration: Theme.normal; easing.type: Easing.OutCubic }
    Connections { target: ui; function onAtChanged() { glide.stop(); root.positionViewAtBeginning() } }
    WheelHandler { onWheel: (w) => root.by_(-(w.pixelDelta.y || w.angleDelta.y)) }
    Rectangle {
        parent: root; anchors { right: parent.right; rightMargin: 6 } width: 4; radius: 2; color: Theme.c.soft; opacity: 0.6
        visible: root.contentHeight > root.height
        height: Math.max(32, root.height * root.visibleArea.heightRatio); y: root.visibleArea.yPosition / Math.max(0.001, 1 - root.visibleArea.heightRatio) * (root.height - height)
    }
}
