import QtQuick
import QtQuick.Window

// Typing on the picture. The letters are the painted mark itself (cairo, as in the file), so nothing can jump when it is finished;
// this TextEdit, in the same font and place, takes the keys, holds the cursor and the selection, and shows the caret where Pango has it.
Item {
    id: root
    property real dpr: 1
    property bool open: false
    property bool filling: false
    readonly property var m: board.textMark

    function tell() { if (open && !filling) board.typed(edit.text, edit.cursorPosition) }

    Connections {
        target: board
        function onTextOpened(text) {
            root.filling = true
            edit.text = text
            edit.cursorPosition = edit.length
            root.filling = false
            root.open = true
            edit.forceActiveFocus()
            blink.restart()
        }
        function onTextClosed() {
            root.open = false
            if (root.Window.window) root.Window.window.takeKeys()
        }
    }

    TextEdit {
        id: edit
        visible: root.open
        x: (root.m.x || 0) / root.dpr
        y: (root.m.y || 0) / root.dpr
        width: Math.max(contentWidth, (root.m.size || 0) / root.dpr) + 4
        font.family: "IBM Plex Sans"
        font.weight: Font.DemiBold
        font.pixelSize: Math.max(1, Math.round((root.m.size || 16) / root.dpr))
        color: "transparent"
        selectedTextColor: "transparent"
        selectionColor: Qt.rgba(0.35, 0.55, 1, 0.45)
        selectByMouse: true
        textFormat: TextEdit.PlainText
        wrapMode: TextEdit.NoWrap
        cursorDelegate: Item {}
        onTextChanged: root.tell()
        onCursorPositionChanged: { root.tell(); blink.restart() }
        Keys.onPressed: (e) => {
            const enter = e.key === Qt.Key_Return || e.key === Qt.Key_Enter
            if (e.key === Qt.Key_Escape || (enter && !(e.modifiers & Qt.ShiftModifier))) {
                e.accepted = true
                board.key(-1, e.key, e.text, e.modifiers, true, e.isAutoRepeat)
            }
        }
    }

    Rectangle {
        id: caret
        readonly property var c: board.caret
        visible: root.open && c.h !== undefined
        x: Math.round(c.x || 0) / root.dpr
        y: Math.round(c.y || 0) / root.dpr
        width: Math.max(2, Math.round((root.m.size || 0) / 18)) / root.dpr
        height: (c.h || 0) / root.dpr
        color: root.m.colour || "white"
        SequentialAnimation on opacity {
            id: blink
            running: root.open && ui.motion
            loops: Animation.Infinite
            PropertyAction { value: 1 }
            PauseAnimation { duration: 530 }
            PropertyAction { value: 0 }
            PauseAnimation { duration: 530 }
        }
    }
}
