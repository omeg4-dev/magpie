import QtQuick

// The caret lives here, whatever else happens. Every key the window knows arrives here first.
Rectangle {
    id: root
    property alias input: input
    signal down(var event)
    signal up(var event)
    height: 44; radius: Theme.boxRadius
    color: Theme.c.well
    Icon { x: 14; anchors.verticalCenter: parent.verticalCenter; name: "search"; tint: input.text ? Theme.c.accent : Theme.c.soft }
    TextInput {
        id: input
        x: 46; width: root.width - x - count.width - 28
        anchors.verticalCenter: parent.verticalCenter
        clip: true; focus: true; selectByMouse: true
        color: Theme.c.text; selectionColor: Theme.c.mark; selectedTextColor: Theme.c.onMark
        font.family: Theme.sans; font.pixelSize: Theme.body; font.weight: ui.weight
        cursorDelegate: Rectangle {
            width: 2; color: Theme.c.accent; visible: input.cursorVisible
        }
        onTextChanged: if (text !== ui.query) wait.restart()
        Keys.onPressed: (e) => root.down(e)
        Keys.onReleased: (e) => root.up(e)
        Label {
            x: 3; anchors.verticalCenter: parent.verticalCenter
            visible: !input.text; color: Theme.c.soft
            text: ui.mode === "screenshots" ? "Search the words in your screenshots" : ui.mode === "starred" ? "Search what you starred" : "Search everything you copied"
        }
    }
    Label { id: count; anchors { right: parent.right; rightMargin: 14; verticalCenter: parent.verticalCenter } font.pixelSize: Theme.small; color: Theme.c.soft
            text: ui.query ? (ui.total === 1 ? "1 match" : ui.total.toLocaleString(Qt.locale("en"), "f", 0) + " matches") : ui.total.toLocaleString(Qt.locale("en"), "f", 0) }
    function now() { wait.stop(); ui.setQuery(input.text) }
    Timer { id: wait; interval: 60; onTriggered: ui.setQuery(input.text) }
    Connections { target: ui; function onQueryChanged() { if (input.text !== ui.query) input.text = ui.query } }
}
