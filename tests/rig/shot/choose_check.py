"""Choosing a region with a real pointer and real keys, and the pixels of what it looks like. PASS or FAIL per line."""
import json
import math
import os
import subprocess
import sys
import time

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.shot.grab import native_rect  # noqa: E402
from magpie.snap import app as program  # noqa: E402
from magpie.snap import conductor  # noqa: E402

import numpy  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6 import QtCore, QtGui, QtQuick  # noqa: E402
from pointer import Pointer  # noqa: E402

OUT, K = os.environ["RIG_OUT"], QtCore.Qt.Key
SIG = os.environ["HYPRLAND_INSTANCE_SIGNATURE"]
bad, first = [], {}


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def hypr(*words):
    return subprocess.run(["hyprctl", "-i", SIG, *words], capture_output=True, text=True, timeout=10).stdout


def array(data, w, h, stride):
    return numpy.frombuffer(data, numpy.uint8).reshape(h, stride // 4, 4)[:, :w, 2::-1].copy()


def qimage(image):
    image = image.convertToFormat(QtGui.QImage.Format.Format_RGB32)
    return array(image.constBits(), image.width(), image.height(), image.bytesPerLine())


# What the very first frame showed: taken at the first swap, before anything is allowed to get dark.
swapped = conductor.Stage._swapped


def watched(stage):
    if stage.frames == 0 and stage.up and stage.shot is not None:
        first[stage.name] = (qimage(stage.win.grabWindow()), array(stage.shot.data, stage.shot.pw, stage.shot.ph, stage.shot.stride))
    swapped(stage)


conductor.Stage._swapped = watched
program.lean()
p = program.Program()
pointer = Pointer()
chosen, whole = [], []
p.choose.chosen.connect(lambda i, box: chosen.append((i, tuple(box))))
p.choose.whole.connect(whole.append)


def send(*lines):
    pointer.send(*lines)
    pointer.wait(len(lines))


def move(x, y):
    send(f"m {x} {y}")


def keys(*words):
    subprocess.run(["wtype", *words], check=True, timeout=10)


def held(*words):
    return subprocess.Popen(["wtype", *words])


def item(n, name):
    return p.snap.stages[n].win.findChild(QtQuick.QQuickItem, name)


def hole(n):
    r = item(n, "choose").property("shown")
    return r.x(), r.y(), r.width(), r.height()


def box(n):
    side = p.choose.side(n)
    return side.kind, (side.bx, side.by, side.bw, side.bh)


def frozen(n):
    s = p.snap.stages[n].shot
    return array(s.data, s.pw, s.ph, s.stride)


def grim(name, output="R1"):
    path = f"{OUT}/{name}.png"
    subprocess.run(["grim", "-o", output, path], check=True, timeout=10)
    return numpy.asarray(Image.open(path).convert("RGB")).copy()


def chrome(n, *names):
    """Where the pill, the loupe and the hint lie on this monitor, in native pixels, with their shadows."""
    out, dpr = [], p.snap.stages[n].dpr
    for name in names:
        it = item(n, name)
        if it is None or not it.isVisible():
            continue
        at = it.mapToScene(QtCore.QPointF(0, 0))
        w, h = it.width(), it.height() + (50 if name == "loupe" else 0)
        side = 90 if name == "loupe" else 24
        wider = 60 if name == "loupe" else 0
        out.append((int((at.x() - wider - 20) * dpr), int((at.y() - 24) * dpr), int((at.x() + w + wider + 20) * dpr), int((at.y() + h + 30) * dpr)))
    return out


def pixels(shown, raw, native, holes_off):
    """(wrong pixels in the hole, wrong pixels in the dark) with the chrome and the two-pixel frame left out."""
    x, y, w, h = native
    dark = numpy.abs(shown.astype(int) - numpy.round(raw * 0.46).astype(int)).max(axis=2) > 1
    light = (shown != raw).any(axis=2)
    keep = numpy.ones(dark.shape, bool)
    for x0, y0, x1, y1 in holes_off:
        keep[max(0, y0):max(0, y1), max(0, x0):max(0, x1)] = False
    inside = numpy.zeros(dark.shape, bool)
    inside[y + 2:y + h - 2, x + 2:x + w - 2] = True
    outside = numpy.ones(dark.shape, bool)
    outside[max(0, y - 1):y + h + 1, max(0, x - 1):x + w + 1] = False
    return int((light & inside & keep).sum()), int((dark & outside & keep).sum()), int((inside & keep).sum()), int((outside & keep).sum())


def to_idle():
    p.snap.cancel()                                   # leaving the editor is not what is being tried here


def script():
    snap = p.snap
    yield 1.2
    hypr("eval", "hl.config({ cursor = { invisible = true } })")
    hypr("dismissnotify")
    move(1000, 1000)
    yield 0.3

    # -- the first frame, and the window under a pointer that has not moved ---------------------------------------
    clients = json.loads(hypr("-j", "clients"))
    on1 = sorted((c for c in clients if c["at"][0] < 2048), key=lambda c: (not c["floating"], c["focusHistoryID"]))
    under = next(c for c in on1 if c["at"][0] <= 300 < c["at"][0] + c["size"][0] and c["at"][1] <= 300 < c["at"][1] + c["size"][1])
    move(300, 300)
    yield 0.3
    first.clear()
    snap.trigger("region", "")
    kind, native = box(0)
    k = snap.stages[0].dpr
    want = native_rect((under["at"][0], under["at"][1]), (under["at"][0] + under["size"][0], under["at"][1] + under["size"][1]), k, (2560, 1440))
    check("the window under the pointer is the box before anything moves", kind == 1 and native == want, native, want)
    yield 0.6
    check("first frames seen", set(first) == {"R1", "R2"}, sorted(first))
    for name, (shown, raw) in sorted(first.items()):
        wrong = int((shown != raw).any(axis=2).sum()) if shown.shape == raw.shape else -1
        check(f"first frame on {name} is the untouched screen", wrong == 0, f"{wrong} pixels differ")
        if wrong:
            at = numpy.argwhere((shown != raw).any(axis=2))
            print("     differ in x", at[:, 1].min(), at[:, 1].max(), "y", at[:, 0].min(), at[:, 0].max())
            Image.fromarray(shown).save(f"{OUT}/choose-first-{name}.png")

    # -- pixels of the window hover -----------------------------------------------------------------------------
    x, y, w, h = native
    shown, raw = grim("choose-window"), frozen(0)
    off = chrome(0, "loupe", "size", "hint")
    inside, outside, ni, no = pixels(shown, raw, native, off)
    check("hole is the untouched picture", inside == 0, f"{inside} of {ni} pixels differ")
    check("dim is 0.54 everywhere, no hairline", outside == 0, f"{outside} of {no} pixels off")
    accent = shown[y + 1, x + w // 2]
    white = shown[y - 1, x + w // 2] if y > 0 else None
    check("frame: light outside, accent inside", white is None or white.min() > 200, "outer", white, "inner", accent)

    # -- the hint -----------------------------------------------------------------------------------------------
    check("no hint yet", not p.choose.hint)
    yield 1.3
    check("hint after doing nothing", p.choose.hint and item(0, "hint").isVisible() and not item(1, "hint").isVisible())
    grim("choose-hint")
    move(330, 320)
    yield 0.2
    check("moving leaves it", p.choose.hint)

    # -- the loupe shows the very pixels ------------------------------------------------------------------------
    stripes = None
    front = on1[0]
    raw = frozen(0)
    fx, fy = round(front["at"][0] * k), round(front["at"][1] * k)
    best = 10                                       # the busiest 40 pixels of any line in the window: its ruler of stripes
    for yy in range(fy + 150, min(1430, fy + round(front["size"][1] * k))):
        if not numpy.array_equal(raw[yy, fx:fx + 250], raw[yy + 8, fx:fx + 250]):
            continue                                # a ruler is the same from line to line, text is not
        flips = numpy.abs(numpy.diff(raw[yy, fx:fx + 250, 0].astype(int))) > 100
        run = numpy.convolve(flips, numpy.ones(40, int), "valid")
        if run.max() > best:
            best, stripes = run.max(), (fx + int(numpy.argmax(run)) + 20, yy + 6)
    check("found one-pixel stripes", stripes is not None, stripes)
    move((stripes[0] + 0.5) / k, (stripes[1] + 0.5) / k)
    yield 0.5
    side = p.choose.side(0)
    shown, raw = grim("choose-loupe"), frozen(0)
    inner = item(0, "cells")
    at = inner.parentItem().mapToScene(QtCore.QPointF(0, 0))
    cell, cells, inset = inner.parentItem().property("cellPx"), inner.parentItem().property("cells"), inner.x()
    left, top = round((at.x() + inset) * k), round((at.y() + inset) * k)
    middle, wrong = cells // 2, []
    for dy in range(-4, 5):
        for dx in range(-4, 5):
            if abs(dx) <= 1 and abs(dy) <= 1 and (dx, dy) != (0, 0):
                continue                                  # under the box around the middle cell
            cx, cy = left + (middle + dx) * cell + cell // 2, top + (middle + dy) * cell + cell // 2
            if numpy.abs(shown[cy, cx].astype(int) - raw[side.iy + dy, side.ix + dx].astype(int)).max() > 2:
                wrong.append((dx, dy, shown[cy, cx].tolist(), raw[side.iy + dy, side.ix + dx].tolist()))
    check("loupe cells are the pixels around the pointer", not wrong, wrong[:4], f"cell {cell}px")
    check("loupe names that pixel", side.colour == "#" + bytes(raw[side.iy, side.ix]).hex() and (side.ix, side.iy) == stripes,
          side.ix, side.iy, side.colour)

    keys("-k", "c")
    yield 0.2
    pasted = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, timeout=5).stdout
    check("C copies the colour", pasted == side.colour and side.flash == f"copied {side.colour}", pasted, side.flash)
    grim("choose-copied")
    yield 1.5
    check("the word goes after 1.4 s", side.flash == "")

    # -- the spring ---------------------------------------------------------------------------------------------
    centres = [((c["at"][0] + c["size"][0] / 2), (c["at"][1] + c["size"][1] / 2), c) for c in on1]
    frames = []

    def sample():
        frames.append((time.perf_counter(), hole(0), item(0, "choose").property("way"), box(0)[0]))

    win = snap.stages[0].win
    worst, seen, outside_monitor = 0.0, 0, 0
    for turn in range(6):
        cx, cy, _c = centres[turn % len(centres)]
        move(cx + 7 * turn, cy)
        yield 0.04
        start = hole(0)
        frames.clear()
        win.afterAnimating.connect(sample)
        cx, cy, _c = centres[(turn + 1) % len(centres)]
        move(cx, cy)
        yield 0.35
        win.afterAnimating.disconnect(sample)
        target = hole(0)
        for t, now, way, _k in frames:
            outside_monitor += now[0] < -0.01 or now[1] < -0.01 or now[0] + now[2] > 2048.01 or now[1] + now[3] > 1152.01
        ends = lambda r: (r[0], r[1], r[0] + r[2], r[1] + r[3])
        for a, b, n in zip(ends(start), ends(target), range(4)):
            if abs(b - a) > 60:
                seen += 1
                past = max((ends(now)[n] - b) * (1 if b > a else -1) for _t, now, _w, _k in frames)
                worst = max(worst, past / abs(b - a) * 100)
    check("spring goes a little past: 1 to 4 % of the way", seen > 0 and 1 <= worst <= 4, f"largest {worst:.2f} % over {seen} edges")
    check("never past the monitor", outside_monitor == 0)

    # redirected in the middle: it goes on from where it is
    move(centres[0][0], centres[0][1])
    yield 0.3
    move(centres[1][0], centres[1][1])
    yield 0.05
    mid = hole(0)
    jumps = []
    win.afterAnimating.connect(sample)
    frames.clear()
    move(centres[2][0], centres[2][1])
    yield 0.3
    win.afterAnimating.disconnect(sample)
    jumps = abs(frames[0][1][0] - mid[0]) + abs(frames[0][1][1] - mid[1]) if frames else 999
    check("redirected from where it was", jumps < 200 and frames[0][2] < 1, f"first frame moved {jumps:.0f} px from the middle of the last")
    if len(frames) > 3:
        settle = next((t for t, _h, way, _k in frames if way == 1), frames[-1][0]) - frames[0][0]
        print(f"     spring at rest after {settle * 1000:.0f} ms, {len(frames)} frames")

    # across the gap between two windows: the frame neither goes out nor jumps
    gap = next(((a, b) for a in on1 for b in on1 if 0 < b["at"][0] - (a["at"][0] + a["size"][0]) < 40
                and max(a["at"][1], b["at"][1]) + 40 < min(a["at"][1] + a["size"][1], b["at"][1] + b["size"][1])), None)
    if gap:
        a, b = gap
        y = max(a["at"][1], b["at"][1]) + 30
        move(a["at"][0] + a["size"][0] - 60, y)
        yield 0.3
        move((a["at"][0] + a["size"][0] + b["at"][0]) / 2, y)
        yield 0.03
        check("in the gap the last window stays", item(0, "choose").property("holed") and box(0)[0] == 0)
        move(b["at"][0] + 60, y)
        yield 0.02
        check("and the next one is sprung to", item(0, "choose").property("way") != 1, item(0, "choose").property("way"))
        yield 0.3
        move((a["at"][0] + a["size"][0] + b["at"][0]) / 2, y)
        yield 0.3
        check("staying on nothing lets it go", not item(0, "choose").property("holed"))
        grim("choose-nothing")
    else:
        print("     no two windows side by side: the gap is not tried")

    # -- a drag begun while the spring is still going -------------------------------------------------------------
    move(centres[0][0], centres[0][1])
    yield 0.3
    move(centres[1][0], centres[1][1])
    yield 0.04
    check("spring under way", item(0, "choose").property("way") != 1, item(0, "choose").property("way"))
    px, py = centres[1][0], centres[1][1]
    frames.clear()
    send("d")
    move(px + 1, py + 1)
    win.afterAnimating.connect(sample)
    yield 0.05
    win.afterAnimating.disconnect(sample)
    want = native_rect((px, py), (px + 1, py + 1), k, (2560, 1440))
    got = tuple(round(v * k) for v in hole(0))
    drawn = [f for f in frames if f[3] == 2]           # the frames drawn once the motion had arrived
    check("the frame is the selection from the first pixel", got == want and drawn and all(tuple(round(v * k) for v in f[1]) == want for f in drawn),
          got, want, f"{len(drawn)} frames")
    move(px + 300.4, py + 200.8)
    yield 0.03
    want = native_rect((px, py), (px + 300.4, py + 200.8), k, (2560, 1440))
    check("edges follow exactly", box(0) == (2, want) and tuple(round(v * k) for v in hole(0)) == want, box(0), want)
    chosen.clear()
    send("u")
    yield 0.1
    to_idle()
    yield 0.4

    # -- drags on both monitors, with real keys -------------------------------------------------------------------
    def begin(x, y):
        move(x, y)
        yield 0.1
        snap.trigger("region", "")
        yield 0.35
        chosen.clear()
        whole.clear()

    yield from begin(200, 150)
    send("d")
    move(700.8, 501.6)
    yield 0.2
    want = native_rect((200, 150), (700.8, 501.6), 1.25, (2560, 1440))
    check("drag on R1", box(0) == (2, want), box(0), want)
    raw, off = frozen(0), chrome(0, "loupe", "size")
    shown = grim("choose-drag")
    inside, outside, ni, no = pixels(shown, raw, want, off)
    check("dragging: hole untouched, dim even", inside == 0 and outside == 0, inside, outside)
    send("u")
    yield 0.15
    check("chosen box on R1", chosen == [(0, want)] and snap.phase == "edit", chosen, want, snap.phase)
    to_idle()
    yield 0.4

    yield from begin(2048 + 300, 200)
    send("d")
    move(2048 + 900, 700)
    yield 0.2
    check("R1 has no loupe, label or lines while the pointer is on R2", not item(0, "loupe").isVisible() and not item(0, "size").isVisible()
          and not p.choose.side(0).here)
    grim("choose-drag-r2", "R2")
    send("u")
    yield 0.15
    check("chosen box on R2", chosen == [(1, (300, 200, 600, 500))], chosen)
    to_idle()
    yield 0.4

    # a click on a window
    under = front
    cx, cy = under["at"][0] + under["size"][0] / 2, under["at"][1] + under["size"][1] / 2
    yield from begin(cx, cy)
    want = box(0)[1]
    send("b")
    yield 0.15
    exact = native_rect((under["at"][0], under["at"][1]), (under["at"][0] + under["size"][0], under["at"][1] + under["size"][1]), 1.25, (2560, 1440))
    check("click takes the window exactly", chosen == [(0, exact)], chosen, exact)
    to_idle()
    yield 0.4

    # Space, Shift, arrows while the button is down
    yield from begin(400, 300)
    send("d")
    move(600, 420)
    yield 0.1
    hand = held("-P", "space", "-s", "700", "-p", "space")
    yield 0.25
    move(660, 450)
    yield 0.1
    want = native_rect((460, 330), (660, 450), 1.25, (2560, 1440))
    check("Space moves the box", box(0) == (2, want), box(0), want)
    hand.wait()
    yield 0.1
    hand = held("-M", "shift", "-P", "Shift_L", "-s", "700", "-p", "Shift_L", "-m", "shift")
    yield 0.25
    move(760, 460)
    yield 0.1
    want = native_rect((460, 330), (760, 460), 1.25, (2560, 1440), (0, 0), True)
    check("Shift makes it square", box(0) == (2, want), box(0), want)
    hand.wait()
    yield 0.1
    move(761, 461)
    yield 0.05
    before = box(0)[1]
    keys("-k", "Right", "-k", "Right", "-M", "shift", "-k", "Down", "-m", "shift")
    yield 0.15
    after = box(0)[1]
    check("arrows: 1 native pixel, 10 with Shift", (after[2] - before[2], after[3] - before[3]) == (2, 10), before, after)
    send("u")
    yield 0.15
    check("what was shown is chosen", chosen == [(0, after)], chosen)
    to_idle()
    yield 0.4

    # the loupe near a corner flips to the other side
    yield from begin(900, 600)
    send("d")
    move(2040, 1145)
    yield 0.4
    loupe = item(0, "loupe")
    check("loupe flips to stay on the monitor", loupe.x() + 112 < 2040 and loupe.y() + 112 < 1145, loupe.x(), loupe.y())
    grim("choose-corner")
    send("u")
    yield 0.15
    to_idle()
    yield 0.4

    # for the eye: a light window under the pointer
    light = next((c for c in on1 if c["title"].endswith("1")), on1[0])
    yield from begin(light["at"][0] + light["size"][0] * 0.62, light["at"][1] + light["size"][1] * 0.4)
    yield 0.3
    grim("choose-light")
    to_idle()
    yield 0.4

    # Esc and Enter
    yield from begin(300, 300)
    keys("-k", "Escape")
    yield 0.4
    check("Esc cancels", snap.phase == "idle" and not any(s.up for s in snap.stages), snap.phase)
    for n, (x, y, size) in enumerate(((500, 500, (2560, 1440)), (2500, 500, (1920, 1080)))):
        yield from begin(x, y)
        keys("-k", "Return")
        yield 0.2
        check(f"Enter takes monitor {n + 1}", whole == [n] and snap.phase == "edit" and (p.board.picW, p.board.picH) == size, whole, snap.phase, (p.board.picW, p.board.picH))
        to_idle()
        yield 0.4

    # -- what an event costs, with the screen listening -----------------------------------------------------------
    yield from begin(300, 300)
    for label, pressed in (("hovering", False), ("dragging", True)):
        if pressed:
            p.choose.press(0, 100.0, 100.0, 0)
        times = []
        for n in range(400):
            a = time.perf_counter()
            p.choose.motion(0, 100.0 + n * 3.3 % 1500, 100.0 + n * 1.7 % 900, 0)
            times.append(time.perf_counter() - a)
            if n % 20 == 0:
                QtCore.QCoreApplication.processEvents()
        times.sort()
        print(f"     {label}: median {times[200] * 1000:.3f} ms, p95 {times[380] * 1000:.3f} ms per event, Python and QML bindings together")
    p.choose.abort(0)
    to_idle()
    yield 0.4

    # -- without movement, everything is instant ------------------------------------------------------------------
    os.environ["RIG_STILL"] = "1"
    with open(os.environ["MAGPIE_CONFIG"]) as f:
        config = f.read()
    with open(os.environ["MAGPIE_CONFIG"], "w") as f:
        f.write(config.replace("shot_animation = true", "shot_animation = false"))
    yield from begin(centres[0][0], centres[0][1])
    move(centres[1][0], centres[1][1])
    yield 0.03
    check("motion off: no spring", item(0, "choose").property("way") == 1)
    to_idle()
    yield 0.3
    with open(os.environ["MAGPIE_CONFIG"], "w") as f:
        f.write(config)


steps, clock = script(), QtCore.QTimer(singleShot=True)


def done(code):
    hypr("eval", "hl.config({ cursor = { invisible = false } })")
    sys.stdout.flush()
    sys.stderr.flush()
    time.sleep(0.2)
    os._exit(code)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        done(int(bool(bad)))


def broken(*what):
    sys.__excepthook__(*what)
    done(1)


clock.timeout.connect(step)
sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
