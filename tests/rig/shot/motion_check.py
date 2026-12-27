"""Every movement, frame by frame: from where it starts, straight to where it rests, on whole pixels, in time. PASS or FAIL per line.

Times are read from the frames of the surface, so one frame (about 16 ms) is as close as they get; the limits allow for that."""
import os
import subprocess
import sys
import time

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PySide6 import QtCore, QtQuick  # noqa: E402
from pointer import Pointer  # noqa: E402

program.lean()
p = program.Program()
bad, K = [], QtCore.Qt.Key
BOXES = [(0, (600, 300, 900, 500)), (1, (200, 150, 700, 400)), (0, (100, 80, 500, 300)), (1, (900, 600, 600, 300)),
         (0, None), (1, None), (0, (1500, 800, 700, 500))]


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def find(item, name):
    if item.objectName() == name or (name == "veil" and item.property("shade") is not None and item.property("going") is not None):
        return item if name != "veil" else next(c for c in item.childItems() if c.property("scale") != 1 or c.childItems())
    for child in item.childItems():
        got = find(child, name)
        if got is not None:
            return got


def state(item):
    """(x, y, w, h) in the scene, scale of its own, and how much of it is seen."""
    a = item.mapToScene(QtCore.QPointF(0, 0))
    b = item.mapToScene(QtCore.QPointF(item.width(), item.height()))
    seen, up = 1.0, item
    while up is not None:
        seen *= up.opacity() if up.isVisible() else 0.0
        up = up.parentItem()
    return a.x(), a.y(), b.x() - a.x(), b.y() - a.y(), item.scale(), seen


NAMES = ("veil", "size", "loupe", "hint", "view", "bar", "strip", "morePopup", "emojiPopup")


class Film:
    def __init__(self, index):
        self.stage = p.snap.stages[index]
        self.items = {n: find(self.stage.win.contentItem(), n) for n in NAMES}
        self.frames, self.flights = [], []                 # flights: (time, t of the flight, where it is bound from)
        self.stage.win.afterAnimating.connect(self.shot)

    def shot(self):
        row = {}
        for name in NAMES:
            item = self.items[name]
            if item is None:
                item = self.items[name] = find(self.stage.win.contentItem(), name)
            if item is None:
                continue
            if name == "view":
                frame = item.property("frame")
                row["cut-out"] = state(frame)
                continue
            row[name] = state(item)
            if name == "size":
                r = find(self.stage.win.contentItem(), "choose").property("shown")
                row["hole"] = (r.x(), r.y(), r.width(), r.height(), 1.0, 1.0)
        self.frames.append((time.perf_counter(), row))
        flight = find(self.stage.win.contentItem(), "flight")
        if flight is not None:
            self.flights.append((time.perf_counter(), flight.property("t"), flight.property("from"), row.get("cut-out")))

    def stop(self):
        self.stage.win.afterAnimating.disconnect(self.shot)


def judge(film, name, dpr):
    """Faults of one thing in one film, and how long it moved (ms)."""
    rows = [(t, r[name]) for t, r in film.frames if name in r]
    if not rows:
        return [], 0.0
    # an unseen thing has no place: only the frames in which it is seen are on its path
    seen = [(t, v) for t, v in rows if v[5] > 0.02]
    faults, first, last = [], None, None
    if not seen:
        return [], 0.0
    if name == "hole":
        seen = [(t, (v[0], v[1], v[0] + v[2], v[1] + v[3], v[4], v[5])) for t, v in seen]
    end = seen[-1][1]
    at_rest = rows[-1][1][5] > 0.02                                 # gone at the end: it has no resting place
    for i, label in enumerate(("x", "y", "w", "h", "scale", "opacity")):
        values = [v[i] for _t, v in seen]
        start, rest = values[0], values[-1]
        span = abs(rest - start)
        slack = max(0.04 * span, 0.02 if i > 3 else 1.0)
        if label == "scale" and name == "cut-out":                      # the lift goes out and comes back
            if max(values) > 1.0125 or min(values) < 0.999 or abs(rest - 1) > 1e-6:
                faults.append(f"scale {min(values):.3f}..{max(values):.3f} rest {rest:.3f}")
            continue
        low, high = min(start, rest) - slack, max(start, rest) + slack
        out = [v for v in values if not low <= v <= high]
        if name == "cut-out" and i < 4:
            out = [v for v in values if abs(v - rest) > 0.0125 * max(end[2], end[3]) + 1]
        if out:
            faults.append(f"{label} off the path: {out[0]:.1f} ({start:.1f} -> {rest:.1f})")
        way, passed, far = (1 if rest > start else -1), False, start
        for v in values:
            passed = passed or (v - rest) * way >= 0
            if not passed and (far - v) * way > slack:
                faults.append(f"{label} goes back: {v:.1f} after {far:.1f}")
                break
            far = v if (v - far) * way > 0 else far
    for i in (0, 1) if at_rest else ():
        if abs(end[i] * dpr - round(end[i] * dpr)) > 0.02:
            faults.append(f"rests between pixels: {'xy'[i]} {end[i] * dpr:.2f}")
    moving = [t for (t, a), (_u, b) in zip(rows[1:], rows) if (b[5] > 0.02 or a[5] > 0.02) and any(abs(x - y) > 1e-3 for x, y in zip(a, b))]
    took = (moving[-1] - moving[0]) * 1000 + 6 if moving else 0.0
    return faults, took


def report(what, films, dprs, first_clean=True):
    faults, took = {}, {}
    for film, dpr in zip(films, dprs):
        for name in sorted({n for _t, r in film.frames for n in r}):
            got, ms = judge(film, name, dpr)
            faults.setdefault(name, []).extend(got)
            took.setdefault(name, []).append(ms)
    for name in faults:
        ms = [m for m in took[name] if m > 0]
        longest = max(ms, default=0)
        check(f"{what}: {name}", not faults[name] and longest <= 240, f"{min(ms, default=0):.0f}-{longest:.0f} ms", *faults[name][:3])


def start(index, serial):
    p.snap.trigger("region", serial)
    film = Film(index)
    return film


def choose_on(index, x, y):
    p.choose.motion(index, float(x), float(y), 0)


def nothing_left():
    return p.snap.phase == "idle" and not any(s.up for s in p.snap.stages)


def serial():
    serial.n += 1
    return f"x{serial.n}"


serial.n = 0


def move(index, x, y):
    """The real pointer, to a place on that monitor (logical)."""
    g = p.snap.stages[index].win.screen().geometry()
    pointer.send(f"m {g.x() + x:.0f} {g.y() + y:.0f}")


def cut_out(index, tool=None):
    move(index, 40, 40)
    yield 0.15
    p.snap.trigger("region", serial())
    yield 0.3
    p.snap._chosen(index, (600, 300, 900, 500))
    yield 0.45
    if tool:
        p.board.setTool(tool)
        yield 0.3


def steps_of(values):
    return max((abs(b - a) for a, b in zip(values, values[1:])), default=0.0)


def letting_go():
    for index in (0, 1):
        move(index, 40, 40)
        yield 0.15
        p.snap.trigger("region", serial())
        yield 0.3
        film = Film(index)
        tools = find(p.snap.stages[index].win.contentItem(), "holder")
        shown = []

        def run_of():
            bar = find(tools, "tools")
            shown.append((time.perf_counter(), bar.property("shown")) if bar is not None else (0, 1.0))

        film.stage.win.afterAnimating.connect(run_of)
        asked = time.perf_counter()
        p.snap._chosen(index, (600, 300, 900, 500))
        yield 0.5
        film.stop()
        film.stage.win.afterAnimating.disconnect(run_of)
        run = [t for t, v in shown if t and abs(v - 1) > 1e-6]
        whole = (run[-1] - asked) * 1000 + 16 if run else 0.0
        rows = [(t, r["bar"]) for t, r in film.frames if "bar" in r and r["bar"][5] > 0.02]
        moving = [t for (t, a), (_u, b) in zip(rows[1:], rows) if any(abs(x - y) > 1e-3 for x, y in zip(a, b))]
        took = (moving[-1] - asked) * 1000 if moving else 0.0
        check(f"letting go to the bar at rest, monitor {index}: 120-200 ms (and a frame)", 120 <= whole <= 216,
              f"the entrance runs {whole:.0f} ms, the last visible step is at {took:.0f} ms, {len(rows)} frames")
        ys = [v[1] for _t, v in rows]
        rest = ys[-1]
        over = max((abs(v - rest) for v in ys[next((n for n, v in enumerate(ys) if (v - rest) * (rest - ys[0]) >= 0), 0):]), default=0)
        print("     bar y by frame", [round(v, 1) for v in ys], f"overshoot {over:.1f}", flush=True)
        p.board.cancel()
        yield 0.3


def flights():
    for index, box_tool in ((0, "arrow"), (1, "arrow")):
        yield from cut_out(index, box_tool)
        film = Film(index)
        frame = find(p.snap.stages[index].win.contentItem(), "view").property("frame")
        before = state(frame)
        flight = find(p.snap.stages[index].win.contentItem(), "flight")
        ends = []
        link = QtCore.QObject.connect(flight, QtCore.SIGNAL("tChanged()"),
                                      lambda: ends.append(time.perf_counter()) if flight.property("t") >= 0.999 else None)
        asked = time.perf_counter()
        p.snap.save()
        yield 0.6
        film.stop()
        QtCore.QObject.disconnect(link)
        flying = [(t, v, src, cut) for t, v, src, cut in film.flights if v > 0]
        arrived = ends[0] if ends else 0.0
        took = (arrived - asked) * 1000
        check(f"flight {index}: in the corner after 200-240 ms (and a frame)", 200 <= took <= 256, f"{took:.0f} ms, {len(flying)} frames")
        src = flying[0][2] if flying else None
        gap = max(abs(a - b) for a, b in zip((src.x(), src.y(), src.width(), src.height()), before)) if src else 999
        check(f"flight {index}: starts exactly on the cut-out", gap <= 0.6, f"{gap:.2f} px off")
        path = [(t, c) for t, v, _s, c in flying if c is not None and c[5] > 0.02]
        centres = [(c[0] + c[2] / 2, c[1] + c[3] / 2) for _t, c in path]
        start = (before[0] + before[2] / 2, before[1] + before[3] / 2)
        whole = max(1.0, ((centres[-1][0] - start[0]) ** 2 + (centres[-1][1] - start[1]) ** 2) ** 0.5) if centres else 1.0
        # no jump: no frame covers more of the way than its share of the time, with a late frame allowed for
        worst, last_t, last = 0.0, asked, start
        for (t, _c), at in zip(path, centres):
            share = ((at[0] - last[0]) ** 2 + (at[1] - last[1]) ** 2) ** 0.5 / whole
            worst = max(worst, share - 3.2 * max(t - last_t, 0.016) / 0.22)
            last_t, last = t, at
        check(f"flight {index}: no jump", bool(centres) and worst <= 0.02, f"{len(centres)} frames, way {whole:.0f} px, worst excess {worst:.2f}")
        tools = [t - asked for t, r in film.frames if any(r.get(n, (0,) * 6)[5] > 0.02 for n in ("bar", "strip"))]
        gone = max(tools, default=0.0) * 1000
        check(f"flight {index}: bar and strip gone first", 0 < gone <= 116 and gone < took, f"last seen {gone:.0f} ms, picture lands {took:.0f} ms")
        yield 0.3
        p.finish.hide_now()
        yield 0.3


def card_item(win):
    return next(c for c in win.contentItem().childItems() if c.childItems())


def saved_card(index):
    """Saved; the card is in the corner. Gives its window and when it showed itself."""
    yield from cut_out(index)
    p.snap.save()
    until = time.perf_counter() + 3
    while time.perf_counter() < until:
        card = p.finish.card
        if card is not None and card.win.property("shown"):
            return card.win, time.perf_counter()
        yield 0.01
    return None, 0.0


def when_gone(win, since, most):
    while not win.property("gone") and time.perf_counter() - since < most:
        yield 0.02
    return time.perf_counter() - since if win.property("gone") else None


def over_card(win):
    g = win.screen().geometry()
    x = g.width() - win.width() + win.property("card_cx") + win.property("card_cw") / 2
    y = g.height() - win.height() + win.property("card_cy") + win.property("card_ch") / 2
    pointer.send(f"m {g.x() + x:.0f} {g.y() + y:.0f}")


class CardFilm:
    def __init__(self, win):
        self.win, self.frames = win, []
        win.afterAnimating.connect(self.shot)

    def shot(self):
        item = card_item(self.win)
        self.frames.append((time.perf_counter(), item.opacity(), item.x()))

    def stop(self):
        self.win.afterAnimating.disconnect(self.shot)


def cards():
    win, shown = yield from saved_card(0)
    check("card: comes", win is not None)
    if win is None:
        return
    stayed = yield from when_gone(win, shown, 8)
    check("card: stays about 6 s", stayed is not None and 5.6 <= stayed <= 6.5, stayed and f"{stayed:.2f} s")
    film = CardFilm(win)
    asked = time.perf_counter()
    yield 0.45
    film.stop()
    seen = [t - asked for t, o, _x in film.frames if o > 0.02]
    took = max(seen, default=0.0) * 1000
    opac = [o for _t, o, _x in film.frames]
    check("card: leaves by fading and moving out", 100 <= took <= 230 and not p.finish.card.up and all(b <= a + 1e-3 for a, b in zip(opac, opac[1:])),
          f"{took:.0f} ms, {len(opac)} frames, unmapped {not p.finish.card.up}")

    win, shown = yield from saved_card(0)
    yield 2.0
    over_card(win)
    yield 5.5
    check("card: pauses under the pointer", not win.property("gone") and card_item(win).opacity() > 0.99, "7.5 s after it came")
    move(0, 40, 40)
    left = time.perf_counter()
    rest = yield from when_gone(win, left, 8)
    check("card: goes on with what was left", rest is not None and 3.4 <= rest <= 4.6, rest and f"{rest:.2f} s after the pointer left")
    yield 0.6

    win, shown = yield from saved_card(0)
    yield 0.3
    film = CardFilm(win)
    p.finish.dismiss()
    yield 0.07
    middle = card_item(win).opacity()
    over_card(win)
    yield 0.5
    film.stop()
    opac = [o for _t, o, _x in film.frames]
    back = [b - a for a, b in zip(opac, opac[1:])]
    check("card: the pointer while it leaves turns it round where it is", 0.05 < middle < 0.95 and not win.property("gone") and opac[-1] > 0.99
          and min(opac) > 0.02 and max(back, default=0) <= 0.45, f"caught at {middle:.2f}, lowest {min(opac):.2f}, largest step up {max(back, default=0):.2f}")
    move(0, 40, 40)
    p.finish.hide_now()
    yield 0.3


def hint():
    for index in (0, 1):
        move(index, 500, 500)
        yield 0.2
        p.snap.trigger("region", serial())
        yield 1.2
        film = Film(index)
        yield 0.8
        film.stop()
        rows = [(t, r["hint"][5]) for t, r in film.frames if "hint" in r]
        part = [t for t, o in rows if 0.02 < o < 0.98]
        took = (part[-1] - part[0]) * 1000 + 16 if part else 0.0
        opac = [o for _t, o in rows]
        check(f"hint {index}: fades in", bool(part) and opac[-1] > 0.98 and 100 <= took <= 230 and all(b >= a - 1e-3 for a, b in zip(opac, opac[1:])),
              f"{took:.0f} ms, {len(part)} frames on the way")
        film = Film(index)
        asked = time.perf_counter()
        p.snap.key(index, int(K.Key_C), "c", 0, True, False)
        p.snap.key(index, int(K.Key_C), "c", 0, False, False)
        yield 0.3
        film.stop()
        seen = [t - asked for t, r in film.frames if r.get("hint", (0,) * 6)[5] > 0.02]
        took = max(seen, default=0.0) * 1000
        check(f"hint {index}: goes at a key", took <= 116, f"{took:.0f} ms")
        p.snap.cancel()
        yield 0.3


def window_middles(index):
    side = p.choose.side(index)
    wins = [side.window_box(w) for w in side.windows]
    return [((b[0] + b[2] / 2) / side.k, (b[1] + b[3] / 2) / side.k) for b in wins if b]


def spring_alone():
    move(0, 40, 40)
    yield 0.2
    p.snap.trigger("region", serial())
    yield 0.4
    mids = window_middles(0)
    print("     windows at", [(round(x), round(y)) for x, y in mids], flush=True)
    worst, seen = 0.0, 0
    for a, b in zip(mids, mids[1:]):
        choose_on(0, *a)
        yield 0.4
        film = Film(0)
        choose_on(0, *b)
        yield 0.35
        film.stop()
        hole = [r["hole"] for _t, r in film.frames if "hole" in r]
        edges = [(h[0], h[1], h[0] + h[2], h[1] + h[3]) for h in hole]
        if len(edges) < 3:
            continue
        for i in range(4):
            start, end = edges[0][i], edges[-1][i]
            if abs(end - start) > 20:
                way = 1 if end > start else -1
                worst, seen = max(worst, max((v[i] - end) * way for v in edges) / abs(end - start)), seen + 1
    check("spring from window to window: overshoot at most 4 %", seen > 0 and worst <= 0.04, f"{worst * 100:.1f} % over {seen} edges")
    p.snap.cancel()
    yield 0.3


def interrupted():
    """Each movement stopped half way and turned round: it goes on from where it was."""
    for index in (0, 1):
        yield from cut_out(index)
        for label, name, there, back in (("More", "morePopup", p.tools.openMore, p.tools.closePopup),
                                         ("emoji", "emojiPopup", p.tools.openEmoji, p.tools.closePopup),
                                         ("strip", "strip", lambda: p.board.setTool("arrow"), lambda: p.board.setTool("select"))):
            film = Film(index)
            there()
            yield 0.05
            seen = find(p.snap.stages[index].win.contentItem(), name)
            middle = state(seen)[5]
            back()
            yield 0.3
            film.stop()
            opac = [r[name][5] for _t, r in film.frames if name in r]
            step = steps_of(opac)
            check(f"{label} {index} turned round half way: no jump", 0 < middle < 0.98 and step <= 0.55 and opac[-1] < 0.02,
                  f"at {middle:.2f}, largest step {step:.2f}, ends {opac[-1]:.2f}")
        film = Film(index)
        p.board.setTool("arrow")
        yield 0.3
        p.board.setTool("blur")
        yield 0.05
        half = state(find(p.snap.stages[index].win.contentItem(), "strip"))[2]
        p.board.setTool("arrow")
        yield 0.3
        film.stop()
        wide = [r["strip"][2] for _t, r in film.frames if "strip" in r and r["strip"][5] > 0.9]
        step = steps_of(wide) / max(1.0, max(wide) - min(wide))
        check(f"strip {index} widths turned round half way: no jump", step <= 0.55 and abs(wide[-1] - max(wide)) < 1, f"half way {half:.0f} px, "
              f"{min(wide):.0f}-{max(wide):.0f}, largest step {step:.2f}")
        p.board.cancel()
        yield 0.3


def script():
    snap = p.snap
    yield 1.2
    move(0, 40, 40)                      # out of the way: the calls below say where the pointer is
    yield 0.2
    # -- choosing, then letting go --------------------------------------------------------------------------------
    hover, edit, early = [], [], []
    for n, (index, box) in enumerate(BOXES):
        film = start(index, f"m{n}")
        dpr = snap.stages[index].dpr
        choose_on(index, 300, 300)
        yield 0.4
        film.stop()
        first = next((r for _t, r in film.frames if r), {})
        early += [f"shot {n}: {name} at {v[5]:.2f}" for name, v in first.items() if name not in ("cut-out", "hole") and v[5] > 0.5]
        hover.append((film, dpr))
        film = Film(index)
        if box is None:
            snap._whole(index)
        else:
            snap._chosen(index, box)
        yield 0.45
        film.stop()
        edit.append((film, dpr))
        p.board.cancel()
        yield 0.3
    report("opening", *zip(*hover))
    report("letting go", *zip(*edit))
    check("no first frame has anything already there", not early, *early[:4])

    # -- popups ---------------------------------------------------------------------------------------------------
    pops = []
    for n, index in enumerate((0, 1)):
        start(index, f"p{n}").stop()
        yield 0.3
        snap._chosen(index, (600, 300, 900, 500))
        yield 0.4
        for opened in (p.tools.openMore, p.tools.openEmoji, lambda: p.board.setTool("arrow"), p.tools.closePopup):
            film = Film(index)
            opened()
            yield 0.35
            film.stop()
            pops.append((film, snap.stages[index].dpr))
        p.board.cancel()
        yield 0.3
    report("popups and strip", *zip(*pops))
    yield from letting_go()
    yield from flights()
    yield from cards()
    yield from hint()
    yield from spring_alone()
    yield from interrupted()

    # -- Esc in the middle, and a new key during the flight -------------------------------------------------------
    for n, (name, wait) in enumerate((("dim fade", 0.04), ("slide", 0.05), ("rest", 0.4))):
        snap.trigger("region", f"e{n}")
        yield 0.3 if name != "dim fade" else wait
        if name != "dim fade":
            snap._chosen(0, (600, 300, 900, 500))
            yield wait
        film = Film(0)
        asked = time.perf_counter()
        snap.cancel()
        yield 0.35
        film.stop()
        took = max((t - asked for t, r in film.frames if r.get("veil", (0,) * 6)[5] > 0.02), default=0.0) * 1000
        check(f"Esc during {name}: gone in at most 100 ms (and a frame)", took <= 116, f"{took:.0f} ms")
        veil = [r["veil"][5] for _t, r in film.frames if "veil" in r]
        rising = [b - a for a, b in zip(veil, veil[1:]) if b - a > 0.02]
        check(f"Esc during {name}: only goes away", nothing_left() and not rising, f"dim {veil[0] if veil else 0:.2f} -> gone")
    snap.trigger("region", "f0")
    yield 0.3
    snap._chosen(0, (600, 300, 900, 500))
    yield 0.4
    snap.save()
    yield 0.07
    film = start(0, "f1")
    yield 0.45
    film.stop()
    first = next((r for _t, r in film.frames if r), {})
    left = [k for k in ("bar", "strip", "cut-out", "veil", "size", "loupe") if k in first and first[k][5] > 0.02]
    check("a key during the flight: the next one starts clean", snap.phase == "choose" and not left, *left,
          "dim by frame", [round(r["veil"][5], 2) for _t, r in film.frames[:6] if "veil" in r])

    # -- a second window during the spring, a drag during the fade ------------------------------------------------
    side = p.choose.side(0)
    wins = [side.window_box(w) for w in side.windows]
    mids = [((b[0] + b[2] / 2) / side.k, (b[1] + b[3] / 2) / side.k) for b in wins if b]
    if len(mids) >= 3:
        choose_on(0, *mids[0])
        yield 0.3
        choose_on(0, *mids[1])
        yield 0.05
        film = Film(0)
        before = find(snap.stages[0].win.contentItem(), "choose").property("shown")
        choose_on(0, *mids[2])
        yield 0.3
        film.stop()
        hole = [r["hole"] for _t, r in film.frames if "hole" in r]
        edges = lambda h: (h[0], h[1], h[0] + h[2], h[1] + h[3])
        start_at = (before.x(), before.y(), before.right(), before.bottom())
        steps = [max(abs(a - b) for a, b in zip(edges(u), edges(v))) for u, v in zip(hole, hole[1:])]
        far = max(abs(a - b) for a, b in zip(start_at, edges(hole[-1])))
        jump = max(abs(a - b) for a, b in zip(start_at, edges(hole[0])))
        check("spring redirected: goes on from where it was", jump <= 0.3 * far + 2, f"first frame {jump:.0f} px of {far:.0f}, "
              f"largest step {max(steps, default=0):.0f}, boxes {[tuple(round(v) for v in h[:4]) for h in hole[:2]]}")
    snap.cancel()
    yield 0.3
    snap.trigger("region", "d0")
    yield 0.04
    film = Film(0)
    p.choose.press(0, 200.0, 200.0, 0)
    p.choose.motion(0, 700.0, 500.0, 0)
    yield 0.3
    film.stop()
    veil = [r["veil"][5] for _t, r in film.frames if "veil" in r]
    hole = [r["hole"][:4] for _t, r in film.frames if "hole" in r]
    check("drag during the dim fade: dim goes on, box exact at once", all(b >= a - 0.02 for a, b in zip(veil, veil[1:])) and
          bool(hole) and max(abs(a - b) for a, b in zip(hole[0], hole[-1])) < 1, hole[:1], hole[-1:])
    subprocess.run(["grim", f"{os.environ['RIG_OUT']}/motion-drag.png"])
    p.choose.abort(0)
    snap.cancel()
    yield 0.3
    check("nothing left on screen", nothing_left())

    # -- without movement -----------------------------------------------------------------------------------------
    with open(os.environ["MAGPIE_CONFIG"]) as f:
        config = f.read()
    with open(os.environ["MAGPIE_CONFIG"], "w") as f:
        f.write(config.replace("shot_animation = true", "shot_animation = false"))
    moved = {}
    for n, index in enumerate((0, 1)):
        snap.trigger("region", f"s{n}")
        yield 0.3
        for act in (lambda: choose_on(index, 300, 300), lambda: choose_on(index, 1200, 700), lambda: snap._chosen(index, (600, 300, 900, 500)),
                    p.tools.openMore, p.tools.openEmoji, p.tools.closePopup):
            film = Film(index)
            act()
            yield 0.3
            film.stop()
            for name in sorted({k for _t, r in film.frames for k in r}):
                _faults, ms = judge(film, name, snap.stages[index].dpr)
                if ms > 40:
                    moved[name] = max(ms, moved.get(name, 0))
        p.board.cancel()
        yield 0.3
    check("motion off: everything is at rest at once", not moved, {k: round(v) for k, v in moved.items()})
    yield from cut_out(0, "arrow")
    film = Film(0)
    p.snap.save()
    yield 0.5
    film.stop()
    flown = [v for _t, v, _s, _c in film.flights if 0 < v < 0.999]
    card = p.finish.card
    check("motion off: no flight, the card is simply there", not flown and card is not None and card.win.property("shown")
          and card_item(card.win).opacity() > 0.99, f"{len(flown)} frames of flight")
    film = CardFilm(card.win)
    p.finish.dismiss()
    yield 0.3
    film.stop()
    partly = [o for _t, o, _x in film.frames if 0.02 < o < 0.98]
    check("motion off: the card is simply gone", not partly and not card.up, f"{len(partly)} frames half seen")
    move(0, 500, 500)
    yield 0.2
    p.snap.trigger("region", serial())
    yield 1.2
    film = Film(0)
    yield 0.8
    film.stop()
    partly = [r["hint"][5] for _t, r in film.frames if "hint" in r and 0.02 < r["hint"][5] < 0.98]
    check("motion off: the hint is simply there", p.choose.hint and not partly, f"{len(partly)} frames half seen")
    p.snap.cancel()
    yield 0.3
    with open(os.environ["MAGPIE_CONFIG"], "w") as f:
        f.write(config)


steps, clock = script(), QtCore.QTimer(singleShot=True)


def done(code):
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
pointer = Pointer()
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
