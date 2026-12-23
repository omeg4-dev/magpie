"""The new window on the planted store, measured like the old one in old.py: bench.py [open grow scroll sharp long]

"work" is one frame from its first line of code to the last drawing command, "interval" the time from swap to swap.
"""

import shutil
import sys

import numpy as np
from desk import OUT, Frames, grab, json, keys, now, os, run, say
from measure import memory, sharpness, spread
from PIL import Image
from PySide6 import QtCore
from watch import Watch

wanted = sys.argv[1:] or ["open", "grow", "scroll", "sharp", "long"]
ORIGIN = QtCore.QPointF(0, 0)


def times(w, name):
    f: Frames = w.frames_seen
    gaps = f.intervals()
    say(what=name, work=spread(list(f.work)), interval=spread(gaps), over12=sum(g > 12 for g in gaps))


def opening(w):
    first, still = [], []
    for _ in range(9):
        watch = Watch(3, (640, 400, 1300, 760))
        yield 0.05
        begin = now() * 1e3
        w.open("clipboard")
        yield 0.45
        seen = [(t - begin, c) for t, c, _ in watch.frames() if t > begin and c > 2000]
        first.append(seen[0][0])
        still.append(seen[-1][0])
        w.close()
        yield 0.3
    say(what="open: first frame on the monitor", **spread(first))
    say(what="open: standing still", **spread(still))


def grow(w):
    w.open("clipboard")
    yield 0.5
    for a, b in (("cards", "Tab"), ("list", "Backtab"), ("cards", "Tab"), ("list", "Backtab")):
        w.frames_seen.reset()
        seen, begin = w.frames_seen.swaps, now()
        keys(w, ("Shift+" if b == "Backtab" else "") + b)
        yield 0.02
        while 0.002 < w.panel.property("size") < 0.998:             # the last steps are less than a pixel: nothing is drawn, and that is no gap
            yield 0.003
        end = now()
        yield 0.35
        answer = round((seen[0] - begin) * 1000, 1)
        seen[:] = [s for s in seen if s <= end]
        say(what="grow: key to first frame", ms=answer)
        times(w, f"grow: to the {a}")
        late = [(n, round(g, 1)) for n, g in enumerate(w.frames_seen.intervals()) if g > 12]
        if late:
            say(what="  which frames", late=late, of=len(seen))
    w.close()
    yield 0.3


def scrolling(w, steps=400, step=26):
    for mode in ("screenshots", "grid", "clipboard"):
        for name in ("cold", "warm"):
            w.open(mode)
            yield 0.6
            if name == "cold":
                w.ui.pictures.provider.trim(0)
                shutil.rmtree(w.ui.pictures.root, ignore_errors=True)          # in the rig's throwaway cache
                w.ui.pictures.root.mkdir(parents=True, exist_ok=True)
            sheet, way = w.panel.property("sheet"), [0]

            def tick():
                if way[0] < steps:
                    way[0] += 1
                    k = way[0] if way[0] <= steps // 2 else steps - way[0]
                    sheet.setProperty("contentY", k * step)

            w.frames_seen.reset()
            w.win.afterAnimating.connect(tick)
            tick()
            while way[0] < steps:
                yield 0.1
            w.win.afterAnimating.disconnect(tick)
            times(w, f"scroll {mode} {name}")
            yield 0.2
            w.close()
            yield 0.3


def sharp(w):
    """Tiles against the best reduction; and in the big view every pixel against the file's."""
    w.open("screenshots")
    yield 1.2
    shot, dpr = grab("bench-tiles"), w.win.devicePixelRatio()
    sheet, got = w.panel.property("sheet"), []
    left, top = w.win.property("leftGap") * dpr, w.win.property("topGap") * dpr
    corner = sheet.mapToScene(ORIGIN)
    for at, box in enumerate(w.ui.lay.boxes[:40]):
        x, y = left + (corner.x() + 8) * dpr + box[0], top + corner.y() * dpr + box[1]
        item = w.ui.shelf.items[at]
        inside = w.ui.fit(at, box[2], box[3])
        if y + box[3] > top + (corner.y() + sheet.height()) * dpr or at == w.ui.shelf.at:
            continue
        size = w.ui.sizes.get(item.sha256)
        if abs(inside[2] - box[2]) > 1 or abs(inside[3] - box[3]) > 1 or size[0] < box[2]:
            continue                                                # cut or not enlarged: compared in the big view
        value = sharpness(shot, (x, y, box[2], box[3]), item.path, cover=False, inset=16)
        if value:
            got.append(value)
    say(what="sharp: tiles", n=len(got), least=round(min(got), 3), mean=round(sum(got) / len(got), 3))
    at = next(i for i, e in enumerate(w.ui.shelf.items) if 500 < (w.ui.sizes.get(e.sha256) or (0,))[0] < 1000 and 300 < w.ui.sizes.get(e.sha256)[1] < 700)
    w.ui.select(at)
    keys(w, "Space")
    yield 0.8
    seen = np.asarray(Image.open(grab("bench-big")).convert("RGB"), dtype=int)
    truth = np.asarray(Image.open(w.ui.shelf.items[at].path).convert("RGB"), dtype=int)
    h, box = truth.shape, w.ui.fit(at, round((w.ui._large[0] - 56 - 48) * dpr), round((w.ui._large[1] - 88 - 24) * dpr))
    x, y = round(left + (36 + 56 + 24) * dpr + box[0]), round(top + (36 + 24) * dpr + box[1])
    cut = seen[y:y + h[0], x:x + h[1]]
    wrong = np.argwhere(abs(cut - truth).max(axis=2) > 2)
    if len(wrong):                                                      # a pointer that rests on it is about 20 × 24
        say(what="  where they are", rows=[int(wrong[:, 0].min()), int(wrong[:, 0].max())], columns=[int(wrong[:, 1].min()), int(wrong[:, 1].max())])
    say(what="sharp: big view, pixels that differ from the file", share=round(float((abs(cut - truth).max(axis=2)[8:-8, 8:-8] > 2).mean()), 5), size=[h[1], h[0]])
    w.close()
    yield 0.3


def long(w):
    """A text of 225,000 characters: chosen, and scrolled."""
    w.open("clipboard")
    yield 0.5
    at = max(range(len(w.ui.shelf.items)), key=lambda i: len(w.ui.shelf.text(i)))
    w.ui.select(at)
    yield 0.4
    w.ui.select(at - 1)
    yield 0.4
    w.frames_seen.reset()
    w.ui.select(at)
    yield 0.4
    times(w, f"long: chosen ({len(w.ui._text)} characters)")
    words, way = w.panel.findChild(QtCore.QObject, "words"), [0]

    def tick():
        if way[0] < 300:
            way[0] += 1
            words.setProperty("contentY", way[0] * 26)

    w.frames_seen.reset()
    w.win.afterAnimating.connect(tick)
    tick()
    while way[0] < 300:
        yield 0.1
    w.win.afterAnimating.disconnect(tick)
    times(w, "long: scrolled")
    w.close()
    yield 0.2


def script(w):
    for name, part in (("open", opening), ("grow", grow), ("scroll", scrolling), ("sharp", sharp), ("long", long)):
        if name in wanted:
            yield from part(w)
    say(what="memory", **memory(os.getpid()))


run(script)
