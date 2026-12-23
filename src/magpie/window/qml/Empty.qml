import QtQuick

Column {
    id: root
    spacing: 8
    readonly property bool asked: ui.query !== ""
    Icon { anchors.horizontalCenter: parent.horizontalCenter; size: 36; name: root.asked ? "search" : ui.mode === "starred" ? "star" : ui.mode === "screenshots" ? "wall" : "list"; tint: Theme.c.soft }
    Item { width: 1; height: 4 }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; font.pixelSize: Theme.title; font.weight: Font.DemiBold; wrapMode: Text.Wrap; maximumLineCount: 2
            text: root.asked ? "Nothing has “" + ui.query + "” in it" : ui.mode === "starred" ? "Nothing starred yet" : ui.mode === "screenshots" ? "No screenshots yet" : "Nothing copied yet" }
    Label { width: parent.width; horizontalAlignment: Text.AlignHCenter; color: Theme.c.soft; wrapMode: Text.Wrap
            text: root.asked ? "Every word has to be in the same entry, in any order. Words in \"quotes\" have to stand together."
                : ui.mode === "starred" ? "Press Ctrl+S on anything you want to find again." : ui.mode === "screenshots" ? "The ones you take show up here." : "Copy something and it is here the next time you look." }
}
