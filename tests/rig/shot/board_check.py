"""The editor with real input on both monitors: at rest the cut-out is the frozen screen, every kind of mark is drawn by hand,
what is seen is what is saved, edges are pulled, crop, zoom, undo, save."""
import math

from board_common import OUT, Desk, bad, check, click, difference, drag, grim, key, move, p, run, shots, the_file, typed  # noqa: F401

from magpie.shot.model import Arrow, Ellipse, Text

BOX = {"R1": (300, 250, 1400, 900), "R2": (200, 150, 1200, 760)}
KINDS = ["arrow", "line", "rect", "ellipse", "pen", "highlighter", "badge", "text", "blur", "pixelate", "redact"]


def one(desk, press):
    board, snap = p.board, p.snap
    x, y, w, h = BOX[desk.name]
    X = lambda dx, dy: (x + dx, y + dy)  # noqa: E731
    yield from move(desk, 40, desk_h(desk) - 40)
    yield 0.6                                             # the desktop's own borders have finished moving
    snap.trigger("region", press)
    yield 0.3
    snap._chosen(desk.index, BOX[desk.name])
    yield 0.6
    seen = grim(desk, f"board-{desk.name}-rest.png")
    frozen = from_surface(snap.stages[desk.index].shot.cut(BOX[desk.name]))
    most, off, where = difference(seen, frozen, BOX[desk.name])
    check(f"{desk.name}: at rest the cut-out is the frozen screen", most == 0, "largest", most, "where", where)

    yield from move(desk, x + 40, y + 250)               # the desk gives its keyboard to what the pointer is on
    yield from typed("a")
    yield from drag(desk, [X(60 + 14 * n, 260 - n * (30 - n) * 0.5 - 3 * n) for n in range(0, 31, 3)])
    yield from typed("l")
    yield from drag(desk, [X(60, 320), X(400, 360)])
    yield from typed("r")
    yield from drag(desk, [X(470, 80), X(700, 250)])
    yield from typed("o")
    cx, cy = 880, 170
    yield from drag(desk, [X(cx + 110 * math.cos(a / 16 * 6.6), cy + 75 * math.sin(a / 16 * 6.6)) for a in range(17)])
    yield from typed("p")
    yield from drag(desk, [X(60 + 20 * n, 440 + 30 * math.sin(n / 2)) for n in range(20)])
    yield from typed("h")
    yield from drag(desk, [X(60, 520), X(420, 525)])
    yield from typed("n")
    yield from click(desk, *X(500, 330))
    yield from click(desk, *X(570, 330))
    yield from typed("t")
    yield from click(desk, *X(640, 320))
    yield from typed("Gq Äy 12")
    check(f"{desk.name}: typing", board.editingText and board.editing.text == "Gq Äy 12", repr(board.editing and board.editing.text))
    yield from move(desk, 40, desk_h(desk) - 40)
    typing = grim(desk, f"board-{desk.name}-typing.png")
    mark = board.textMark
    yield from key("Return")
    check(f"{desk.name}: Enter finishes the text, saves nothing", snap.phase == "edit" and not board.editingText, snap.phase)
    yield from move(desk, 40, desk_h(desk) - 40)
    board.selected = None
    board._dirty()
    yield 0.1
    done = grim(desk, f"board-{desk.name}-typed.png")
    area = (int(mark["x"]) - 10, int(mark["y"]) - 10, int(mark["w"]) + 40, int(mark["h"]) + 20)
    d = difference(typing, done.crop((area[0], area[1], area[0] + area[2], area[1] + area[3])), area)
    check(f"{desk.name}: nothing jumps when the text is finished (the caret aside)", d[1] <= 4 * area[3], d)
    yield from typed("b")
    yield from drag(desk, [X(60, 580), X(380, 700)])
    yield from typed("x")
    yield from drag(desk, [X(430, 580), X(700, 700)])
    yield from typed("d")
    yield from drag(desk, [X(750, 600), X(980, 650)])
    kinds = [i.kind for i in board.doc.items]
    check(f"{desk.name}: every kind of mark by hand", sorted(set(kinds)) == sorted(KINDS) and len(kinds) == len(KINDS) + 1, kinds)
    ring = next(i for i in board.doc.items if isinstance(i, Ellipse))
    check(f"{desk.name}: a loop made the ring round it", abs(ring.bounds()[2] - 220) < 40, [round(v) for v in ring.bounds()])

    yield from typed("v")
    yield from click(desk, 40, desk_h(desk) - 40)
    yield 0.8                                             # the exact blur comes from the worker
    seen = grim(desk, f"board-{desk.name}-marks.png")
    most, off, where = difference(seen, the_file(), BOX[desk.name])
    the_file().save(OUT / f"board-{desk.name}-file.png")
    check(f"{desk.name}: view at 100 % against the saved file", most <= 7, "largest", most, "off by >3:", off, where)

    # select, move, handles, keys
    arrow = next(i for i in board.doc.items if isinstance(i, Arrow))
    tail = arrow.p0
    mid = arrow.curve.at(0.5)
    yield from drag(desk, [X(*mid), X(mid[0] + 40, mid[1] + 24)])
    check(f"{desk.name}: a mark is picked and moved", abs(arrow.p0[0] - tail[0] - 40) <= 1 and abs(arrow.p0[1] - tail[1] - 24) <= 1,
          arrow.p0, tail)
    yield from drag(desk, [X(*arrow.p1), X(arrow.p1[0] + 30, arrow.p1[1] + 30)])
    check(f"{desk.name}: its handle drags the tip", board.selected is not None and board.selected.id == arrow.id)
    at = board.selected.p0
    yield from key("Right", "shift")
    check(f"{desk.name}: Shift+arrow moves by 10", round(board.selected.p0[0] - at[0]) == 10)
    seen = grim(desk, f"board-{desk.name}-selected.png")
    yield from key("Delete")
    check(f"{desk.name}: Delete", len(board.doc.items) == len(KINDS))
    yield from key("z", "ctrl")
    check(f"{desk.name}: Ctrl+Z brings it back", len(board.doc.items) == len(KINDS) + 1)

    # double click on the text
    text = next(i for i in board.doc.items if isinstance(i, Text))
    yield from click(desk, *X(text.x + 30, text.y + text.h / 2))
    send_double(desk, *X(text.x + 30, text.y + text.h / 2))
    yield 0.3
    check(f"{desk.name}: double click edits the text", board.editing is not None and board.editing.kind == "text")
    yield from key("Escape")
    check(f"{desk.name}: Esc finishes it, the screenshot stays", snap.phase == "edit" and not board.editingText)

    # zoom and home
    yield from click(desk, 40, desk_h(desk) - 40)
    yield from move(desk, *X(400, 300))
    from board_common import send
    send("w -3")
    yield 0.6
    check(f"{desk.name}: the wheel zooms round the pointer", board.zoom > 140 and not board.atHome, board.zoom)
    grim(desk, f"board-{desk.name}-zoomed.png")
    yield from typed("0")
    yield 0.6
    check(f"{desk.name}: 0 goes home", board.atHome and board.frameRect.x() == x and board.zoom == 100, board.frameRect)

    # crop
    yield from typed("c")
    yield from drag(desk, [X(40, 40), X(1100, 720)])
    check(f"{desk.name}: a crop box", board.cropping)
    grim(desk, f"board-{desk.name}-cropbox.png")
    yield from key("Return")
    check(f"{desk.name}: Enter applies it, saves nothing", snap.phase == "edit" and not board.cropping and board.picW == 1060, board.picW, board.picH)
    r = board.frameRect
    check(f"{desk.name}: what is left stays where it was", (r.x(), r.y()) == (x + 40, y + 40), r)
    yield from typed("v")
    yield from click(desk, 40, desk_h(desk) - 40)
    yield 0.8
    seen = grim(desk, f"board-{desk.name}-cropped.png")
    most, off, where = difference(seen, the_file(), (x + 40, y + 40, 1060, 680))
    check(f"{desk.name}: cropped view against the file", most <= 7, "largest", most, "off by >3:", off, where)

    # pulling edges: the left one out, the lower right corner in
    n, rect_at = len(board.doc.items), board.doc.items[1].bounds()
    yield from move(desk, x + 40, y + 300)
    yield 0.2
    check(f"{desk.name}: the edge under the pointer lights up", board.edges["hot"] == "w", board.edges)
    grim(desk, f"board-{desk.name}-edge.png")
    send(desk.at(x + 40, y + 300))
    send("d")
    yield 0.05
    for px in range(x + 20, x - 101, -20):
        send(desk.at(px, y + 300))
        yield 0.02
    yield 0.2
    check(f"{desk.name}: the frame follows the pointer", abs(board.frameRect.x() - (x - 100)) <= 1, board.frameRect)
    grim(desk, f"board-{desk.name}-pulling.png")
    send("u")
    yield 0.4
    check(f"{desk.name}: released: cut again, marks stay", abs(board.picW - 1200) <= 1 and len(board.doc.items) == n
          and abs(board.doc.items[1].bounds()[0] - rect_at[0] - (board.picW - 1060)) < 1e-6, board.picW, len(board.doc.items))
    yield from move(desk, 40, desk_h(desk) - 40)
    yield 0.3                                             # the edge bars fade
    seen = grim(desk, f"board-{desk.name}-pulled.png")
    rr = board.frameRect
    most, off, where = difference(seen, the_file(), (int(rr.x()), int(rr.y()), board.picW, board.picH))
    the_file().save(OUT / f"board-{desk.name}-pfile.png")
    check(f"{desk.name}: pulled view against the file", most <= 7, "largest", most, "off by >3:", off, where)
    yield from drag(desk, [(x + 1100, y + 720), (x + 800, y + 500)])
    check(f"{desk.name}: a corner pulled in", abs(board.frameRect.right() - (x + 800)) <= 1 and abs(board.frameRect.bottom() - (y + 500)) <= 1, board.frameRect)
    yield from key("z", "ctrl")
    check(f"{desk.name}: one undo step", abs(board.picW - 1200) <= 1 and len(board.doc.items) == n, board.picW, len(board.doc.items))
    yield from key("z", "ctrl")
    yield from key("z", "ctrl")
    check(f"{desk.name}: undo back through the crop", board.picW == w and board.frameRect.x() == x, board.picW, board.frameRect)

    count = len(shots())
    want = the_file()
    yield from key("Return")
    yield 1.5
    saved = shots()
    check(f"{desk.name}: Enter saves", snap.phase == "idle" and len(saved) == count + 1, snap.phase, len(saved))
    if len(saved) > count:
        from PIL import Image, ImageChops
        d = ImageChops.difference(Image.open(saved[-1]).convert("RGB"), want)
        check(f"{desk.name}: the saved file is the picture", d.getbbox() is None, d.getbbox())


def from_surface(s):
    from PIL import Image
    s.flush()
    return Image.frombuffer("RGB", (s.get_width(), s.get_height()), bytes(s.get_data()), "raw", "BGRX", s.get_stride(), 1)


def desk_h(desk):
    return 1440 if desk.name == "R1" else 1080


def send_double(desk, x, y):
    from board_common import send
    send(desk.at(x, y), "b", "s 60", "b")


def script():
    yield from one(Desk("R1"), "1")
    yield 0.5
    yield from one(Desk("R2"), "2")


run(script)
