import QtQuick

Text {
    property bool code: false
    color: Theme.c.text
    font.family: code ? Theme.mono : Theme.sans
    font.weight: code ? 400 : ui.weight
    font.pixelSize: code ? Theme.body - 1 : Theme.body
    font.features: code ? Theme.plain : Theme.figures
    textFormat: Text.PlainText
    elide: textFormat === Text.PlainText ? Text.ElideRight : Text.ElideNone
    clip: textFormat !== Text.PlainText
}
