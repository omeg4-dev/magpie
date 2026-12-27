import QtQuick

// One mark: its textures and rectangles, on whole native pixels of the picture. `stretch` is for the moment after a zoom, before it is
// painted again; `dx`, `dy` move a mark under the hand without painting it; `pop` counts up when a new arrow or ring is let go.
Item {
    id: mark
    property real dpr: 1
    required property var tiles
    required property real stretch
    required property int dx
    required property int dy
    required property int pop
    required property real cx
    required property real cy
    property int room: 0                  // delegates are only ever added: a redrawn arrow keeps the ones it has
    property real bounce: 1
    x: dx / dpr
    y: dy / dpr
    onTilesChanged: if (tiles.length > room) room = tiles.length
    Component.onCompleted: room = tiles.length
    onPopChanged: if (pop > 0 && ui.motion) spring.restart()
    transform: Scale { origin.x: mark.cx / mark.dpr; origin.y: mark.cy / mark.dpr; xScale: mark.bounce; yScale: mark.bounce }

    SequentialAnimation {
        id: spring
        NumberAnimation { target: mark; property: "bounce"; from: 1; to: 1.045; duration: 60; easing.type: Easing.OutQuad }
        NumberAnimation { target: mark; property: "bounce"; to: 1; duration: 100; easing.type: Easing.OutBack }
    }

    Item {
        scale: mark.stretch
        transformOrigin: Item.TopLeft
        Repeater {
            model: mark.room
            delegate: Item {
                id: piece
                required property int index
                readonly property var t: index < mark.tiles.length ? mark.tiles[index] : null
                visible: t !== null
                x: t ? t.x / mark.dpr : 0; y: t ? t.y / mark.dpr : 0
                width: t ? t.w / mark.dpr : 0; height: t ? t.h / mark.dpr : 0
                clip: t ? t.clip : false
                Rectangle { anchors.fill: parent; visible: piece.t !== null && piece.t.colour !== ""; color: visible ? piece.t.colour : "transparent" }
                Image {
                    x: piece.t ? piece.t.ix / mark.dpr : 0; y: piece.t ? piece.t.iy / mark.dpr : 0
                    width: piece.t ? piece.t.iw / mark.dpr : 0; height: piece.t ? piece.t.ih / mark.dpr : 0
                    source: piece.t ? piece.t.url : ""
                    cache: false; asynchronous: false
                    smooth: piece.t !== null && (piece.t.smooth || mark.stretch !== 1)
                }
            }
        }
    }
}
