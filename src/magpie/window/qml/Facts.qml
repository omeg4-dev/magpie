import QtQuick

Column {
    id: root
    readonly property var e: ui.chosen
    spacing: 4
    Label { width: parent.width; visible: !!root.e.name; text: root.e.name || ""; font.weight: Font.Medium; elide: Text.ElideMiddle }
    Row {
        spacing: 14
        Repeater { model: root.e.line || []; Label { required property string modelData; text: modelData; font.pixelSize: Theme.small; color: Theme.c.soft } }
    }
    Label { width: parent.width; text: root.e.when || ""; font.pixelSize: Theme.small; color: Theme.c.soft }
    Label { width: parent.width; visible: !!root.e.folder; text: root.e.folder || ""; code: true; font.pixelSize: Theme.small; color: Theme.c.soft; elide: Text.ElideMiddle }
}
