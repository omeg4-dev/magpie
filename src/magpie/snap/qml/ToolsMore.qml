import QtQuick
import "../../window/qml" as Kit

// The tools that are not on the bar, by name and key.
ToolsSurface {
    id: root
    readonly property var rows: [["line", "line", "Line", "L"], ["highlighter", "highlighter", "Highlighter", "H"], ["badge", "badge", "Numbered step", "N"],
                                 ["pixelate", "pixelate", "Pixelate", "X"], ["redact", "redact", "Redact", "D"]]
    radius: Kit.Theme.boxRadius + 4
    width: 216; height: rows.length * 36 + 12
    Column {
        x: 6; y: 6
        Repeater {
            model: root.rows
            Item {
                id: row
                objectName: "more-" + modelData[0]
                required property var modelData
                width: 204; height: 36
                Rectangle { anchors.fill: parent; radius: Kit.Theme.boxRadius - 2; color: area.pressed ? Kit.Theme.c.pressed : Kit.Theme.c.raised; visible: area.containsMouse }
                Kit.Icon { x: 10; anchors.verticalCenter: parent.verticalCenter; name: row.modelData[1]; tint: area.containsMouse ? Kit.Theme.c.text : Kit.Theme.c.soft }
                Kit.Label { x: 40; anchors.verticalCenter: parent.verticalCenter; text: row.modelData[2] }
                Kit.Label { anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter } text: row.modelData[3]; color: Kit.Theme.c.soft; font.pixelSize: Kit.Theme.small }
                MouseArea {
                    id: area
                    anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor
                    onClicked: { tools.closePopup(); board.setTool(row.modelData[0]) }
                }
            }
        }
    }
}
