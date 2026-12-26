import QtQuick
import QtQuick.Effects
import "../../window/qml" as Kit

// Nine times the pixels around the pointer, in a circle, cut from the frozen picture by the graphics card. One source pixel is a
// whole number of screen pixels, so every cell is as wide as its neighbour and the boxed one is exactly the one that is named.
Item {
    id: root
    property Item ground: null                  // the Image with the frozen screen
    property real dpr: 1
    property int ix: 0
    property int iy: 0

    readonly property int cellPx: Math.round(9 * dpr)
    readonly property real cell: cellPx / dpr
    readonly property int cells: Math.ceil(112 / cell) | 1
    readonly property real glassSide: cells * cell
    readonly property real inset: Math.round((112 - glassSide) / 2 * dpr) / dpr
    readonly property bool round: GraphicsInfo.api !== GraphicsInfo.Software
    readonly property real px: 1 / dpr

    width: 112
    height: 112

    Kit.Shadow { x: -14; y: -10; width: 140; height: 140; radius: root.round ? 42 : 8; spread: 14 }

    Item {
        id: glass
        objectName: "cells"
        x: root.inset; y: root.inset
        width: root.glassSide; height: root.glassSide
        visible: !root.round
        layer.enabled: root.round
        Rectangle { anchors.fill: parent; color: "black" }
        Loader {
            anchors.fill: parent
            sourceComponent: root.round ? cut : blown
        }
    }
    Component {
        id: cut
        ShaderEffectSource {
            sourceItem: root.ground
            sourceRect: Qt.rect((root.ix - (root.cells - 1) / 2) / root.dpr, (root.iy - (root.cells - 1) / 2) / root.dpr,
                                root.cells / root.dpr, root.cells / root.dpr)
            textureSize: Qt.size(root.cells, root.cells)
            smooth: false
        }
    }
    // Without a graphics card there is no cutting out of another item: the whole picture, blown up, seen through a small window.
    Component {
        id: blown
        Item {
            clip: true
            Image {
                source: root.ground ? root.ground.source : ""
                x: -(root.ix - (root.cells - 1) / 2) * root.cell
                y: -(root.iy - (root.cells - 1) / 2) * root.cell
                width: implicitWidth * root.cell
                height: implicitHeight * root.cell
                cache: false; smooth: false; asynchronous: false
            }
        }
    }
    Item {
        id: circle
        anchors.fill: glass
        visible: false
        layer.enabled: root.round
        layer.smooth: true
        Rectangle { x: -root.inset; y: -root.inset; width: 112; height: 112; radius: 56; antialiasing: true }
    }
    Loader {
        anchors.fill: glass
        active: root.round
        sourceComponent: MultiEffect {
            source: glass
            maskSource: circle
            maskEnabled: true
            maskThresholdMin: 0.5
            maskSpreadAtMin: 1.0
            autoPaddingEnabled: false
        }
    }

    // The pixel under the pointer: a light box with a dark one around it, so that it shows on any ground.
    Rectangle {
        readonly property real at: root.inset + (root.cells - 1) / 2 * root.cell
        x: at - 3 * root.px; y: x
        width: root.cell + 6 * root.px; height: width
        color: "transparent"
        border { width: root.px; color: Qt.rgba(0, 0, 0, 0.6) }
        Rectangle {
            anchors.fill: parent; anchors.margins: root.px
            color: "transparent"
            border { width: 2 * root.px; color: Qt.rgba(1, 1, 1, 0.95) }
        }
    }

    Rectangle {                                 // the ring, and a dark seam outside it for light grounds
        anchors.fill: parent; anchors.margins: -1
        radius: root.round ? width / 2 : 8
        color: "transparent"
        border { width: 1; color: Qt.rgba(0, 0, 0, 0.35) }
        antialiasing: true
    }
    Rectangle {
        anchors.fill: parent
        radius: root.round ? 56 : 8
        color: "transparent"
        border { width: 2; color: Kit.Theme.c.accent }
        antialiasing: true
    }
}
