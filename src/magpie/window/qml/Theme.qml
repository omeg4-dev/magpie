pragma Singleton
import QtQuick

// One scale each for type, corners, room and time. The colours come from the wallpaper, by way of look.py.
QtObject {
    readonly property var c: ui.theme
    readonly property real dpr: ui.dpr

    readonly property string sans: ui.sans
    readonly property string mono: "FiraCode Nerd Font Mono"
    readonly property int heading: 22
    readonly property int title: 17
    readonly property int body: 15
    readonly property int small: 13
    readonly property var figures: ({ "tnum": 1 })
    readonly property var plain: ({ "liga": 0, "calt": 0 })     // copied code shows what was copied, not an arrow

    readonly property int cardRadius: 20
    readonly property int boxRadius: 12
    readonly property int tileRadius: 8

    readonly property int quick: ui.motion ? 110 : 0
    readonly property int normal: ui.motion ? 160 : 0
    readonly property int slow: ui.motion ? 190 : 0

    function px(v) { return Math.round(v * dpr) / dpr }
    function clear(c, a) { const q = Qt.color(c); return Qt.rgba(q.r, q.g, q.b, a) }
}
