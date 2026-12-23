import QtQuick

Image {
    property string name: ""
    property color tint: Theme.c.soft
    property int size: 20
    width: size; height: size
    source: name && size >= 1 ? "image://magpie/icon/" + name + "/" + tint.toString().slice(-6) + "/" + Math.round(size * Theme.dpr) : ""
}
