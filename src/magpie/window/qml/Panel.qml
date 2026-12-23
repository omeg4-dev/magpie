import QtQuick

// The card. Its surface has the size of the large one from the start and is clear; only what is drawn grows.
Item {
    id: root
    readonly property var f: ui.frame
    readonly property bool large: ui.kind !== "list" || (ui.big && ui.chosen.image === true)
    readonly property bool wall: ui.kind === "wall"
    readonly property Item sheet: ui.kind === "list" ? list : ui.kind === "cards" ? cards : wallSheet
    property alias search: search
    property alias tips: tips
    property alias pulling: slider.force                        // for pictures of it: a pointer cannot hold still in one
    property alias scrolled: slider.position
    property alias big: big
    readonly property rect small: Qt.rect(Math.round((f.largeW - f.smallW) / 8) * 4, Math.max(0, Math.round((f.largeH - f.smallH) * 0.33 / 4) * 4), f.smallW, f.smallH)
    property real size: large ? 1 : 0
    Behavior on size { enabled: ui.settled && ui.motion; NumberAnimation { duration: Theme.slow; easing.type: Easing.OutCubic } }

    function mix(a, b) { return size === 0 ? a : size === 1 ? b : Theme.px(a + (b - a) * size) }
    function enlarge() {
        if (ui.at < 0 || ui.big) return
        if (!ui.chosen.image || ui.kind === "list") return big.open(null)
        sheet.reveal(ui.at, true)
        const p = sheet.mapToItem(big, 0, 0)
        big.open([p.x + sheet.bleed + sheet.place(ui.at, 0), p.y + sheet.place(ui.at, 1) - sheet.shownY, sheet.place(ui.at, 2), sheet.place(ui.at, 3)])
    }
    BorderImage {
        readonly property int r: Theme.cardRadius
        readonly property int s: root.f.shadow
        x: card.x - s; y: card.y - s + 6; width: card.width + 2 * s; height: card.height + 2 * s
        source: "image://magpie/shadow/" + r + "/" + s
        border { left: 2 * s + r; right: 2 * s + r; top: 2 * s + r; bottom: 2 * s + r }
    }
    Rectangle {
        id: card
        objectName: "card"
        x: root.f.shadow + root.mix(root.small.x, 0); y: root.f.shadow + root.mix(root.small.y, 0)
        width: root.mix(root.small.width, root.f.largeW); height: root.mix(root.small.height, root.f.largeH)
        radius: Theme.cardRadius; color: Theme.c.ink
        Item {
            anchors.fill: parent; clip: root.size > 0 && root.size < 1
            Rectangle { width: root.f.rail; height: parent.height; color: Theme.c.rail; topLeftRadius: Theme.cardRadius; bottomLeftRadius: Theme.cardRadius }
            Rail { width: root.f.rail; height: parent.height }
            SearchBox {
                id: search
                x: root.f.rail + 16; y: 16; width: root.wall ? 720 : area.width - 16 - (ui.kind === "list" ? root.f.slim : root.f.slide)
                onDown: (e) => root.press(e)
                onUp: (e) => root.release(e)
            }
            Item {
                id: area
                x: root.f.rail; y: root.f.top; height: parent.height - y
                width: (root.wall ? card.width : card.width - root.f.pane) - x
                clip: true
                Sheet { id: list; kind: "list"; visible: ui.kind === kind; x: root.f.pad - bleed; width: root.f.smallW - root.f.rail - root.f.pane - x; height: parent.height; pool: 14; ring: false; cell: ListCell {} }
                Sheet { id: cards; kind: "cards"; visible: ui.kind === kind; x: root.f.pad - bleed; width: parent.width - x; height: parent.height; pool: 32; cell: CardCell {} }
                Sheet { id: wallSheet; kind: "wall"; visible: ui.kind === kind; x: root.f.pad - bleed; width: parent.width - x; height: parent.height; pool: 90; radius: Theme.tileRadius
                        cell: WallCell {} onOpened: root.enlarge() }
                Slider { id: slider; objectName: "slider"; sheet: root.sheet; anchors { right: parent.right; top: parent.top; bottom: parent.bottom; topMargin: 4; bottomMargin: 16 } width: ui.kind === "list" ? root.f.slim : root.f.slide }
                Empty { visible: ui.total === 0; width: 360; anchors.horizontalCenter: parent.horizontalCenter; y: Math.round(parent.height * 0.26) }
            }
            Preview { visible: !root.wall; x: card.width - width; width: root.f.pane; height: parent.height }
            Big { id: big; x: root.f.rail; width: card.width - x; height: parent.height }
            Rectangle {
                visible: opacity > 0; opacity: ui.toast ? 1 : 0
                anchors { horizontalCenter: parent.horizontalCenter; bottom: parent.bottom; bottomMargin: ui.big ? 104 : 20 }
                width: said.width + 32; height: 44; radius: Theme.boxRadius; color: Theme.c.text
                Behavior on opacity { NumberAnimation { duration: Theme.quick } }
                Row {
                    id: said
                    property string kept: ""
                    anchors.centerIn: parent; spacing: 16
                    Label { text: said.kept; color: Theme.c.ink }
                    Label { visible: said.kept === "Deleted"; text: "Undo"; font.weight: Font.DemiBold; font.underline: true; color: Theme.c.ink
                            HoverHandler { cursorShape: Qt.PointingHandCursor } TapHandler { onTapped: ui.undo() } }
                }
                Connections { target: ui; function onToastChanged() { if (ui.toast) { said.kept = ui.toast; gone.restart() } } }
                Timer { id: gone; interval: 6000; onTriggered: ui.say("") }
            }
        }
        Rectangle { anchors.fill: parent; radius: parent.radius; color: "transparent"; border { width: 1; color: Theme.c.edge } }
    }
    Tips { id: tips; anchors.fill: parent }
    DropArea { x: card.x; y: card.y; width: card.width; height: card.height; onExited: ui.dragLeft() }
    function home() { list.go(0, true); cards.go(0, true); wallSheet.go(0, true); if (search.input.text !== ui.query) search.input.text = ui.query; search.input.forceActiveFocus() }

    Connections {
        target: ui
        function onLayoutChanged() { root.take() }
        function onAtChanged() { root.sheet.reveal(ui.at, false) }
    }
    function take() {
        const s = root.sheet
        if (s.key === ui.layoutKey) return s.go(0, true)
        const next = JSON.parse(ui.layout)
        if (next.kind !== s.kind) return
        s.key = ui.layoutKey
        s.take(next)
    }
    Component.onCompleted: take()

    // Escape and Enter work when they are let go of. The press only counts here if it began here.
    property int held: 0
    function press(e) {
        const ctrl = e.modifiers & Qt.ControlModifier, shift = e.modifiers & Qt.ShiftModifier, input = search.input
        const grid = ui.kind !== "list", text = input.text
        e.accepted = true
        if (e.key === Qt.Key_Escape || e.key === Qt.Key_Return || e.key === Qt.Key_Enter) held = e.isAutoRepeat ? held : e.key
        else if (e.key === Qt.Key_Tab) ui.turn(1)
        else if (e.key === Qt.Key_Backtab) ui.turn(-1)
        else if (e.key === Qt.Key_Down) ui.move(ui.big ? 1 : 0, ui.big ? 0 : 1)
        else if (e.key === Qt.Key_Up) ui.move(ui.big ? -1 : 0, ui.big ? 0 : -1)
        else if (e.key === Qt.Key_Right && (ui.big || (grid && input.cursorPosition === text.length))) ui.move(1, 0)
        else if (e.key === Qt.Key_Left && (ui.big || (grid && (text === "" || input.cursorPosition === 0 || input.cursorPosition === text.length)))) ui.move(-1, 0)
        else if (e.key === Qt.Key_PageDown) ui.move(0, page())
        else if (e.key === Qt.Key_PageUp) ui.move(0, -page())
        else if (e.key === Qt.Key_Home && ctrl) ui.select(0)
        else if (e.key === Qt.Key_End && ctrl) ui.select(ui.total - 1)
        else if (e.key === Qt.Key_Space && text === "") { if (ui.big) ui.setBig(false); else enlarge() }
        else if (e.key === Qt.Key_Delete && input.cursorPosition === text.length && input.selectedText === "") ui.remove()
        else if (ctrl && e.key === Qt.Key_S) ui.star(-1)
        else if (ctrl && e.key === Qt.Key_O) ui.do("open")
        else if (ctrl && shift && e.key === Qt.Key_C) ui.do("path")
        else if (ctrl && !shift && e.key === Qt.Key_Z && ui.toast === "Deleted") ui.undo()
        else e.accepted = false
    }
    function release(e) {
        if (e.isAutoRepeat || e.key !== held) return
        held = 0
        e.accepted = true
        if (e.key !== Qt.Key_Escape) { search.now(); ui.do("copy") }
        else if (ui.big) ui.setBig(false)
        else ui.do("leave")
    }
    function page() { const h = ui.kind === "list" ? root.f.row : ui.kind === "cards" ? root.f.card + 12 : 200; return Math.max(1, Math.floor(root.sheet.height / h) - 1) }
}
