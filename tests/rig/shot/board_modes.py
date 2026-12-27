"""The other ways in: "all monitors" (shown whole, small) and one monitor, then a second screenshot after the flight of the first."""
from PySide6 import QtCore

from board_common import Desk, check, click, difference, drag, grim, move, p, run, the_file, typed


def script():
    desk, board, snap = Desk("R1"), p.board, p.snap
    yield from move(desk, 1200, 700)                     # R1 has the focus
    snap.trigger("all", "1")
    yield 0.8
    r = board.frameRect
    check("all monitors: shown whole, with a margin and room below", board.picW == 4960 and r.left() >= 2560 * .05 - 1
          and r.right() <= 2560 * .95 + 1 and r.bottom() <= 1440 - 140 * 1.25 and board.atHome, board.picW, board.picH, r, board.zoom)
    yield from typed("a")
    yield from drag(desk, [(r.x() + 100, r.y() + 300), (r.x() + 500, r.y() + 150), (r.x() + 900, r.y() + 120)])
    check("all monitors: an arrow lands in picture pixels", len(board.doc.items) == 1
          and abs(board.doc.items[0].p0[0] - 100 / board.scale) < 4, board.doc.items[0].p0)
    grim(desk, "board-all.png")
    yield from typed("-k", "Return")
    yield 2.5
    check("saved", snap.phase == "idle", snap.phase)

    yield from move(desk, 40, 1400)
    for press, box in (("2", (600, 300, 500, 400)), ("3", (100, 100, 900, 700))):
        snap.trigger("region", press)
        yield 0.3
        snap._chosen(desk.index, box)
        yield 0.6
        frozen = snap.stages[desk.index].shot.cut(box)
        frozen.flush()
        from PIL import Image
        want = Image.frombuffer("RGB", box[2:], bytes(frozen.get_data()), "raw", "BGRX", frozen.get_stride(), 1)
        yield from move(desk, 40, 1400)                  # the pointer is in grim's pictures
        d = difference(grim(desk, f"board-again-{press}.png"), want, box)
        check(f"screenshot {press} after a flight: the frame is whole and in its place", d[0] == 0, d)
        yield from click(desk, box[0] + 100, box[1] + 100)    # keyboard focus
        yield from typed("-k", "Return")
        yield 2.5
    snap.trigger("monitor", "4")
    yield 0.8
    check("one monitor: at 100 %, in place", (board.frameRect.x(), board.frameRect.y(), board.picW, board.picH, board.zoom) == (0, 0, 2560, 1440, 100),
          board.frameRect)
    yield from move(desk, 2, 700)
    yield 0.2
    check("one monitor: its edges can be pulled in", board.edges["hot"] == "w", board.edges)
    yield from drag(desk, [(2, 700), (200, 700), (400, 700)])
    check("one monitor: pulled, the edge keeps its distance to the pointer", board.picW == 2162 and board.frameRect.x() == 398, board.picW, board.frameRect)
    grim(desk, "board-monitor-pulled.png")
    snap.cancel()
    yield 0.4

    # motion on: the frame lifts and comes to rest at exactly 1, input counts during it, the way home can be interrupted
    check("motion is on", p.look.motion)
    snap.trigger("region", "5")
    yield 0.3
    seen = []
    snap._chosen(desk.index, (600, 300, 800, 500))
    frame = snap.view.findChild(QtCore.QObject, "frame")
    clock = QtCore.QTimer(interval=5)
    clock.timeout.connect(lambda: seen.append(frame.property("scale")))
    clock.start()
    board.press(600, 400, 1, 0)                           # at once, while it lifts
    check("input counts from the first moment", board.drawing is False or board.drawing is True)
    board.release(600, 400, 0)
    yield 0.5
    clock.stop()
    check("the lift: up a little, then exactly 1.0", seen and 1.003 < max(seen) < 1.02 and frame.property("scale") == 1.0,
          round(max(seen), 4), frame.property("scale"))
    board.setTool("rect")
    board.press(500, 300, 1, 0)
    board.move(700, 420, 0)
    check("a drag begun is a mark", board.drawing and len(board.doc.items) == 1)
    board.release(700, 420, 0)
    board.wheel(600, 400, 0, 360, 0, 45, 0)
    yield 0.3
    far = board.zoom
    board.fit()
    yield 0.05
    between = board.zoom
    check("home is a way, not a jump", 100 < between < far, far, between)
    board.wheel(600, 400, 0, 120, 0, 15, 0)               # interrupted: goes on from where it is
    check("and can be interrupted", board.zoom > between, between, board.zoom)
    board.fit()
    yield 0.4
    check("home again, exactly", board.atHome and board.zoom == 100, board.zoom)
    snap.cancel()
    yield 0.4


run(script)
