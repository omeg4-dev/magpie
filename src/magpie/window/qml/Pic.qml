import QtQuick

// An entry's picture at exactly the pixels it covers. Until it is there, its tile keeps the place.
Item {
    id: root
    property string place: ""
    property int at: -1
    property int rev: ui.rev
    property int radius: Theme.tileRadius
    property bool whole: false
    property bool ground: true
    readonly property int pw: Math.round(width * Theme.dpr)
    readonly property int ph: Math.round(height * Theme.dpr)
    property string key: ""
    property bool frozen: false                                 // while the box changes size, the last bitmap is stretched
    property bool broken: false
    signal arrived()
    function ask() {
        if (frozen) return
        broken = false
        key = at >= 0 && pw > 0 && ph > 0 ? ui.picture(place, at, pw, ph, Math.round(radius * Theme.dpr), whole) : ""
        image.source = key ? ui.url(key) : ""
        broken = key !== "" && ui.broken(key)
        if (image.source != "") arrived()
    }
    onAtChanged: ask()
    onPwChanged: ask()
    onPhChanged: ask()
    onFrozenChanged: ask()
    onPlaceChanged: ask()
    onRevChanged: ask()
    Connections {
        target: ui
        function onGone(key) { if (key === root.key) { image.source = ""; root.ask() } }
        function onReady(key, url) { if (key === root.key) { root.broken = url === ""; image.source = url; if (url) root.arrived() } }
    }
    Rectangle { anchors.fill: parent; visible: root.ground; radius: root.radius; color: Theme.c.tile }
    Image { id: image; anchors.fill: parent; cache: false; smooth: root.frozen }
    Icon { visible: root.broken; anchors.centerIn: parent; name: "picture"; size: Math.min(28, root.height * 0.6) }
}
