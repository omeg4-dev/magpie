"""The bar next to the cut-out, with real pointer events and real keys in the nested Hyprland: where it goes, what every button does,
the picker, and the work per frame while it slides. PASS or FAIL per line; pictures land in $RIG_OUT/tools-*.png.

    tests/rig/shot/run.sh tools_check.py [places|trace|slide|buttons|picker|frames|looks ...]
"""
import os
import subprocess
import sys
import time

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PySide6 import QtCore  # noqa: E402

from magpie.shot import upscale  # noqa: E402

# A stand-in for the upscaler: the real one wants the graphics card for seconds.
FAKE = os.path.join(os.environ["RIG_OUT"], "fake-esrgan")
with open(FAKE, "w") as f:
    f.write("""#!/usr/bin/env python3
import sys, time
from PIL import Image
a = dict(zip(sys.argv[1::2], sys.argv[2::2]))
for p in (10, 45, 80):
    print(f"{p}.00%", file=sys.stderr, flush=True); time.sleep(0.4)
im = Image.open(a["-i"]); im.resize((im.width * 4, im.height * 4)).save(a["-o"])
""")
os.chmod(FAKE, 0o755)
upscale.binary = lambda: FAKE

from pointer import Pointer  # noqa: E402

program.lean()
p = program.Program()
WHAT = sys.argv[1:] or ["places", "trace", "slide", "buttons", "picker", "frames"]
OUT, bad = os.environ["RIG_OUT"], []
K = QtCore.Qt.Key


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def grab(name):
    subprocess.run(["grim", f"{OUT}/tools-{name}.png"], check=True)


def find(name, item=None):
    item = item or p.snap.editor
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find(name, child)
        if found is not None:
            return found
    return None


def offset():
    g = p.snap.active.screen.geometry()
    return g.x(), g.y()


def rect(name):
    """Where this item is on the desktop now, logical."""
    item = find(name)
    a = item.mapToScene(QtCore.QPointF(0, 0))
    b = item.mapToScene(QtCore.QPointF(item.width(), item.height()))
    ox, oy = offset()
    return a.x() + ox, a.y() + oy, b.x() - a.x(), b.y() - a.y()


def click(name, at=(0.5, 0.5)):
    x, y, w, h = rect(name)
    pointer.send(f"m {x + w * at[0]:.1f} {y + h * at[1]:.1f}", "b")


def drag(x0, y0, x1, y1, steps=12, release=True):
    lines = [f"m {x0} {y0}", "d"]
    lines += [f"m {x0 + (x1 - x0) * n / steps:.1f} {y0 + (y1 - y0) * n / steps:.1f}" for n in range(1, steps + 1)]
    pointer.send(*lines, *(["u"] if release else []))


def park():
    ox, oy = offset() if p.snap.active else (0, 0)
    pointer.send(f"m {ox + 4} {oy + 500}")


def monitor(name):
    return next(s.index for s in p.snap.stages if s.name == name)


serial = [0]


def open_at(name, box):
    """`box` in native pixels of that monitor, or None for all of it."""
    serial[0] += 1
    p.snap.trigger("region", f"t{serial[0]}")
    index = monitor(name)
    stage = p.snap.stages[index]
    if box is None:
        box = (0, 0, stage.shot.pw, stage.shot.ph)
    p.snap._chosen(index, box)


def close():
    p.board.cancel()


BOXES = {
    "R1": {"middle": (900, 450, 700, 400), "top-left": (0, 0, 300, 200), "top-right": (2260, 0, 300, 200), "bottom-left": (0, 1240, 300, 200),
           "bottom-right": (2260, 1240, 300, 200), "tiny-tl": (0, 0, 10, 10), "tiny-br": (2550, 1430, 10, 10), "tall": (800, 60, 900, 1320), "whole": None},
    "R2": {"middle": (600, 330, 600, 320), "bottom-right": (1620, 880, 300, 200), "tiny-tr": (1910, 0, 10, 10), "whole": None},
}


def places():
    for mon, boxes in BOXES.items():
        for what, box in boxes.items():
            open_at(mon, box)
            yield 0.5
            x, y, w, h = rect("bar")
            ox, oy = offset()
            screen = p.snap.active.screen.geometry()
            inside = x - ox >= 11.9 and y - oy >= 11.9 and x - ox + w <= screen.width() - 11.9 and y - oy + h <= screen.height() - 11.9
            dpr = p.snap.active.dpr
            whole = all(abs(v * dpr - round(v * dpr)) < 0.02 for v in (x - ox, y - oy))
            view = p.snap.view.property("box")
            covers = not (x - ox + w <= view.x() or x - ox >= view.right() or y - oy + h <= view.y() or y - oy >= view.bottom())
            room = view.bottom() + 10 + 52 <= screen.height() - 12 or view.y() - 62 >= 12
            check(f"{mon} {what}: on screen, on whole pixels, not over the cut-out", inside and whole and not (covers and room),
                  f"bar {x - ox:.1f},{y - oy:.1f} {w:.0f}x{h:.0f} covers={covers}")
            grab(f"{mon}-{what}")
            close()
            yield 0.35


def history_of_draw(mon="R1"):
    ox, oy = offset()
    x, y, w, h = rect("view")
    box = p.snap.view.property("box")
    drag(ox + box.x() + box.width() * 0.2, oy + box.y() + box.height() * 0.3, ox + box.x() + box.width() * 0.7, oy + box.y() + box.height() * 0.6)


def slide():
    """A click at every moment of the slide, ten on each monitor: each one has to count."""
    b = p.board
    for mon in ("R1", "R2"):
        missed = []
        for n in range(10):
            open_at(mon, (600, 300, 900, 500))
            yield 0.01 + n * 0.012
            shown, before = find("tools").property("shown") if find("tools") else None, rect("tool-arrow")
            click("tool-arrow")
            yield 0.25
            if b.tool != "arrow":
                missed.append((n, shown, [round(v, 1) for v in before], [round(v, 1) for v in rect("tool-arrow")], b.tool))
            close()
            yield 0.35
        check(f"{mon}: ten clicks while the bar slides, all counted", not missed, missed)


def trace():
    """Where the bar is in every frame of its slide: it may only move those 14 pixels, up or down."""
    for mon in ("R1", "R2"):
        jumps = []
        for n in range(12):
            box = (600, 300, 900, 500) if n % 2 else (200, 150, 700, 400)
            open_at(mon, box)
            seen, until = [], time.perf_counter() + 0.3
            while time.perf_counter() < until:
                yield 0.004
                if find("tools") is not None and find("tool-arrow") is not None:
                    v = p.snap.view.property("box")
                    seen.append((round(find("tools").property("shown"), 2), *[round(a, 1) for a in rect("tool-arrow")[:2]],
                                 (round(v.x()), round(v.y()), round(v.width()), round(v.height()))))
            rest = seen[-1]
            off = [a for a in seen if a[0] > 0 and (abs(a[1] - rest[1]) > 1 or abs(a[2] - rest[2]) > 16)]
            if off:
                jumps.append((n, len(off), off[0], off[-1], rest))
            close()
            yield 0.35
        check(f"{mon}: the bar slides in at its own place", not jumps, *jumps)


def buttons():
    b = p.board
    for mon in ("R1", "R2"):
        open_at(mon, (600, 300, 900, 500))
        yield 0.04                                        # still sliding
        click("tool-arrow")
        yield 0.25
        check(f"{mon}: a click while the bar slides takes the tool", b.tool == "arrow", b.tool)
        close()
        yield 0.35
    open_at("R1", (600, 300, 900, 500))
    yield 0.6
    for name in ("arrow", "ellipse", "rect", "pen", "text", "blur", "crop"):
        click("tool-" + name)
        yield 0.3
        ok = b.tool == name
        park()
        yield 0.25
        grab(f"tool-{name}")
        click("tool-" + name)
        yield 0.2
        check(f"button {name}: takes the tool, a second click puts it down", ok and b.tool == "select", b.tool)
    click("tool-more")
    yield 0.4
    check("More opens", p.tools.popup == "more")
    grab("more")
    for name in ("line", "highlighter", "badge", "pixelate", "redact"):
        if p.tools.popup != "more":
            click("tool-more")
            yield 0.3
        click("more-" + name)
        yield 0.3
        ok = b.tool == name and p.tools.popup == ""
        click("tool-more")                                # holds the tool: puts it down
        yield 0.2
        check(f"More > {name}, and the More button puts it down", ok and b.tool == "select", b.tool)
    click("tool-more")
    yield 0.3
    p.snap.key(0, K.Key_Escape, "", 0, True, False)
    p.snap.key(0, K.Key_Escape, "", 0, False, False)
    yield 0.2
    check("Esc closes More and nothing else", p.tools.popup == "" and p.snap.phase == "edit")

    click("tool-arrow")
    yield 0.3
    history_of_draw()
    yield 0.5
    check("an arrow was drawn under the pointer", b.canUndo and len(b.doc.items) == 1, len(b.doc.items))
    park()
    yield 0.3
    grab("after-arrow")
    for n, style in enumerate(("outline", "puffy", "marker", "plain", "swoosh")):
        click("style-" + style)
        yield 0.15
        check(f"style {style}", b.style == style, b.style)
    for n in (8, 2, 0):
        click(f"colour-{n}")
        yield 0.15
        check(f"colour {n + 1}", b.colour == n, b.colour)
    for n in (3, 1):
        click(f"size-{n}")
        yield 0.15
        check(f"size {n + 1}", b.size == n, b.size)
    click("undo")
    yield 0.3
    steps = b.canRedo
    click("redo")
    yield 0.3
    check("undo and redo", steps and not b.canRedo)
    click("tool-arrow")                                   # put it down, then pick the arrow itself
    yield 0.2
    item = b.doc.items[0]
    ox, oy = offset()
    box = p.snap.view.property("box")
    pointer.send(f"m {ox + box.x() + (item.p0[0] + item.p1[0]) / 2 / 1.25} {oy + box.y() + (item.p0[1] + item.p1[1]) / 2 / 1.25}", "b")
    yield 0.4
    if not b.canDelete:
        b._select(item)
        b._dirty()
        yield 0.3
    park()
    yield 0.3
    grab("selected")
    click("delete")
    yield 0.3
    check("delete", not b.doc.items, len(b.doc.items))

    click("tool-rect")
    yield 0.3
    click("filled")
    yield 0.2
    check("filled", b.fill is True)
    park()
    yield 0.3
    grab("tool-rect-filled")
    click("filled")
    yield 0.2
    click("tool-rect")

    b.wheel(800, 400, 0, 360, 0, 0, 0)                    # a mouse wheel as the board should see it
    yield 0.5
    shown = find("zoomRoom").isVisible()
    park()
    yield 0.2
    grab("zoomed")
    click("zoom")
    yield 0.5
    check("zoom shows when not 100 %, a click goes back", shown and b.zoom == 100 and not find("zoomRoom").isVisible(), b.zoom)

    click("tool-arrow")
    yield 0.3
    x, y, w, h = rect("bar")
    drag(x + 40, y - 140, x + w / 2, y + h / 2, release=False)
    yield 0.5
    ducked = find("tools").property("ducked")
    faded = find("all").property("opacity")
    grab("ducked")
    pointer.send("u")
    yield 0.4
    check("the bar steps aside while something is drawn under it, and comes back", ducked and faded < 0.3 and find("all").property("opacity") > 0.98, faded)
    b.undo()

    check("upscale is offered and suggested for a small picture", find("upscaling").isVisible() and p.tools.upInfo(b.picW, b.picH)["suggest"])
    wide = b.picW
    click("up2")
    yield 0.7
    park()
    check("upscaling shows progress", p.tools.upState == "busy" and p.tools.upProgress > 0, p.tools.upProgress)
    grab("upscaling")
    yield 2.0
    check("the picture is twice as wide", b.picW == 2 * wide and p.tools.upState == "idle", b.picW)
    yield 0.3
    grab("upscaled")
    click("up4")                                           # now too large, or a second upscale: either way nothing breaks
    yield 0.1
    close()
    yield 0.4
    check("closing cancels the upscale", p.tools.upState == "idle")

    open_at("R1", (600, 300, 900, 500))
    yield 0.5
    click("close")
    yield 0.4
    check("Close closes", p.snap.phase == "idle")
    open_at("R1", (600, 300, 900, 500))
    yield 0.5
    before = sum(len(f) for *_, f in os.walk(os.environ["RIG_SHOTS"]))
    click("save")
    yield 1.2
    check("Save saves", p.snap.phase == "idle" and sum(len(f) for *_, f in os.walk(os.environ["RIG_SHOTS"])) == before + 1, p.snap.phase)


def picker():
    b, e = p.board, p.tools.emoji_
    open_at("R1", (600, 300, 900, 500))
    yield 0.6
    click("tool-emoji")
    yield 0.8
    check("the picker opens with the cursor in its search field", p.tools.popup == "emoji" and find("emojiSearch").property("activeFocus"))
    park()
    yield 0.3
    grab("picker")
    subprocess.run(["wtype", "fire"])
    yield 0.7
    check("typing searches", e.query == "fire" and len(e.chars) > 3, e.query, len(e.chars))
    grab("picker-fire")
    subprocess.run(["wtype", "-k", "Right", "-k", "Left"])
    yield 0.2
    subprocess.run(["wtype", "-k", "Return"])
    yield 0.6
    check("Enter takes the first: a sticker on the picture, nothing saved", p.snap.phase == "edit" and len(b.doc.items) == 1 and p.tools.popup == "",
          p.snap.phase, len(b.doc.items))
    grab("sticker")
    t = time.time()
    while e.sharpening and time.time() - t < 20:
        yield 0.25
    check("sharpening ends", not e.sharpening, f"{time.time() - t:.1f} s")
    click("tool-emoji")
    yield 0.6
    subprocess.run(["wtype", "-k", "Escape"])
    yield 0.4
    check("Esc closes only the picker", p.tools.popup == "" and p.snap.phase == "edit")
    b.key(0, int(K.Key_E), "e", 0, True, False)
    b.key(0, int(K.Key_E), "e", 0, False, False)
    yield 0.6
    check("E opens it, recent first", p.tools.popup == "emoji" and e.groupName == "recent" and len(e.chars) >= 1, e.groupName)
    park()
    yield 0.2
    grab("picker-recent")
    click("group-1")
    yield 0.6
    check("a group", e.groupName == "Smileys & Emotion" and len(e.chars) > 100)
    ox, oy = offset()
    x, y, w, h = rect("emojiGrid")
    pointer.send(f"m {x + w / 2} {y + h / 2}", "w 3")
    yield 0.6
    check("the wheel glides the grid", find("emojiGrid").property("contentY") > 100, find("emojiGrid").property("contentY"))
    grab("picker-scrolled")
    ids = [x["id"] for x in e.platformList]
    if len(ids) > 1:
        click("platform-" + ids[1])
        yield 1.0
        check("another platform", e.platformId == ids[1], e.platformId)
        grab("picker-platform")
        click("platform-" + ids[0])
        yield 0.3
    count = len(b.doc.items)
    x, y, w, h = rect("emojiGrid")
    pointer.send(f"m {x + 23} {y + 30}", "b")
    yield 0.6
    check("a click on one takes it", len(b.doc.items) == count + 1 and p.tools.popup == "")
    click("tool-emoji")
    yield 0.4
    pointer.send("m 100 100", "b")
    yield 0.4
    check("a click outside closes the picker", p.tools.popup == "" and p.snap.phase == "edit")
    close()
    yield 0.4


class Frames:
    def __init__(self, win):
        self.work, self._from = [], 0.0
        win.afterAnimating.connect(self._begin)
        win.afterRendering.connect(self._end, QtCore.Qt.ConnectionType.DirectConnection)

    def _begin(self):
        self._from = time.perf_counter()

    def _end(self):
        self.work.append((time.perf_counter() - self._from) * 1000)


def frames():
    for mon, box in (("R1", (900, 450, 700, 400)), ("R2", (600, 330, 600, 320))):
        stage = p.snap.stages[monitor(mon)]
        seen = Frames(stage.win)
        work = []
        for n in range(6):
            open_at(mon, box)
            yield 0.02
            del seen.work[:-1]
            yield 0.3
            work += seen.work
            close()
            yield 0.3
        stage.win.afterAnimating.disconnect(seen._begin)
        work.sort()
        check(f"{mon}: work per frame while the bar slides, p95 <= 4 ms", work and work[int(len(work) * 0.95)] <= 4,
              f"n={len(work)} median={work[len(work) // 2]:.2f} p95={work[int(len(work) * 0.95)]:.2f} max={work[-1]:.2f}")


def looks():
    for what, box in (("look", (700, 400, 1100, 600)),):
        open_at("R1", box)
        yield 0.6
        p.board.setTool("arrow")
        yield 0.3
        history_of_draw()
        yield 0.5
        park()
        yield 0.3
        grab(f"{what}-arrow")
        x, y, w, h = rect("tool-arrow")
        pointer.send(f"m {x + 18} {y + 18}")
        yield 0.8
        grab(f"{what}-tip")
        p.board.setTool("ellipse")
        yield 0.3
        grab(f"{what}-ellipse")
        p.tools.openMore()
        yield 0.4
        grab(f"{what}-more")
        p.tools.openEmoji()
        yield 0.9
        grab(f"{what}-emoji")
        p.tools.closePopup()
        p.tools._on_where(p.tools._turn, True, "/tmp")
        p.tools._upscale_state("error", error="Upscale failed: out of graphics memory")
        yield 0.4
        park()
        grab(f"{what}-missing")
        close()
        yield 0.4


def script():
    yield 1.6
    for what in WHAT:
        yield from globals()[what]()


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        sys.stdout.flush()
        os._exit(bool(bad))


def broken(*what):
    sys.__excepthook__(*what)
    sys.stderr.flush()
    time.sleep(0.2)
    os._exit(1)


pointer = Pointer()
clock.timeout.connect(step)
sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
