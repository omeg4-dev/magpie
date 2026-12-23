"""How sharp and how fast the editor is. Same handlers, so it runs on any checkout.

    tests/rig/run.sh bench.py [sharp|arrow|blur|open …]      GSK_RENDERER=gl|vulkan to compare

"Redraw" is everything one pointer move costs on the UI thread: the handler, then
the frame clock's whole paint cycle (layout, snapshot, GSK render and submit).
"""

import json
import math
import sys

from PIL import Image

from rig import OUT, Rig, finish, now, picture, stats

rig = Rig()
e = rig.editor


def sharp() -> dict:
    """A 1-px black/white pattern at 100 %: how much of its contrast reaches the screen."""
    w, h = 1200, 800
    im = Image.new("RGB", (w, h))
    im.putdata([(255,) * 3 if (x if x < w // 2 else y) % 2 else (0,) * 3
                for y in range(h) for x in range(w)])
    rig.open(im)
    shot = Image.open(rig.grim("sharp.png")).convert("L")
    x0, y0, x1, y1 = rig.widget_box(e.canvas)
    cx, cy = (x0 + x1) // 2, (y0 + y1) // 2
    px = shot.load()
    across = [abs(px[x, cy] - px[x + 1, cy]) for x in range(cx - 500, cx - 100)]
    down = [abs(px[cx + 300, y] - px[cx + 300, y + 1]) for y in range(cy - 300, cy + 300)]
    rig.close()
    return {"zoom": e.view.percent, "vertical lines": round(sum(across) / len(across) / 255, 3),
            "horizontal lines": round(sum(down) / len(down) / 255, 3)}


def _frames(points, tool: str) -> list[tuple[float, float, float]]:
    """(handler ms, paint ms, size) per pointer move, one move per frame."""
    clock = e.get_frame_clock()
    mark: dict = {}
    ids = [clock.connect("before-paint", lambda *_: mark.setdefault("from", now())),
           clock.connect("after-paint", lambda *_: mark.__setitem__("to", now()))]
    rig.tool(tool)
    out = []
    e_begin = points[0]
    screen = [e.view.to_screen(*p) for p in points]
    from rig import Gesture
    sx, sy = screen[0]
    g = Gesture(sx, sy)
    e._drag_begin(g, sx, sy)
    rig.pump(0.05)
    for p, (x, y) in zip(points[1:], screen[1:]):
        mark.clear()
        t0 = now()
        e._drag_update(g, x - sx, y - sy)
        t1 = now()
        rig.until(lambda: "to" in mark, 1.0)
        out.append(((t1 - t0) * 1e3, (mark["to"] - mark["from"]) * 1e3,
                    math.dist(e_begin, p)))
    e._drag_end(g, x - sx, y - sy)
    rig.pump(0.2)
    for i in ids:
        clock.disconnect(i)
    return out


def _ten_marks() -> None:
    from magpie.shot.model import Tool

    for i in range(10):
        x, y = 150 + 220 * i, 200 + 100 * (i % 3)
        rig.tool(("arrow", "ellipse", "rect", "pen")[i % 4])
        rig.drag([(x + 3 * k, y + 60 * math.sin(k / 9)) for k in range(0, 60, 3)])
        rig.pump(0.02)
    rig.tool(Tool.ARROW.value)


def arrow() -> dict:
    """In the default style; then a shorter run for each of the others."""
    out = _arrow("swoosh", 160, runs=3)
    if hasattr(e, "_set_style"):
        out["other styles"] = {s: _arrow(s, 60)["redraw"] for s in ("outline", "puffy", "marker", "plain")}
        rig.tool("arrow")
        e._set_style("swoosh")
    return out


def _arrow(style: str, n: int, runs: int = 1) -> dict:
    rig.open(picture(2560, 1440))
    if hasattr(e, "_set_style"):
        for tool in ("ellipse", "arrow"):
            rig.tool(tool)
            e._set_style(style)
    _ten_marks()
    path = [(300 + 1500 * i / n, 1150 - 520 * math.sin(math.pi * 0.8 * i / n)) for i in range(n + 1)]
    f = []
    for _ in range(runs):               # other programs are running too: pool a few
        f += _frames(path, "arrow")
        e._undo()
        rig.pump(0.1)
    rig.close()
    total = [a + b for a, b, _ in f]
    by = {}
    for lo, hi in ((0, 300), (300, 700), (700, 1100), (1100, 1600)):
        part = [a + b for a, b, d in f if lo <= d < hi]
        if part:
            by[f"{lo}-{hi} px"] = stats(part)
    return {"redraw": stats(total), "handler": stats([a for a, _, _ in f]),
            "paint": stats([b for _, b, _ in f]), "by length": by}


def blur() -> dict:
    out = {}
    for tool in ("blur", "pixelate"):
        rig.open(picture(2560, 1440))
        n = 90
        f = _frames([(300 + 1600 * i / n, 250 + 900 * i / n) for i in range(n + 1)], tool)
        rig.close()
        out[tool] = {"redraw": stats([a + b for a, b, _ in f])}
    return out


def opening() -> dict:
    """Key press to the end of the editor's first painted frame, and the worst stall after it."""
    first, stall = [], []
    for _ in range(9):
        seen: list[float] = []
        state = {}

        def mapped(*_a):
            clock = e.get_frame_clock()
            state["id"] = (clock, clock.connect("after-paint", lambda *_: seen.append(now())))

        hid = e.connect("map", mapped)
        t0 = now()
        rig.shot.trigger("monitor")
        rig.until(lambda: seen, 3.0)
        first.append((seen[0] - t0) * 1e3)
        worst, end = 0.0, now() + 0.4
        while now() < end:
            t = now()
            rig.ctx.iteration(False)
            worst = max(worst, now() - t)
        stall.append(worst * 1e3)
        clock, sid = state["id"]
        clock.disconnect(sid)
        e.disconnect(hid)
        rig.close()
    return {"first frame": stats(first[1:]), "longest stall in the next 400 ms": stats(stall[1:])}


def _quiet() -> None:
    """The emoji sheet is drawn once, right after the program starts, on a thread that
    wants the same interpreter. Let it finish."""
    rig.open(picture(400, 300))
    rig.pump(2.0)
    rig.close()


TESTS = {"sharp": sharp, "arrow": arrow, "blur": blur, "open": opening}
result: dict = {}
_quiet()
for name in sys.argv[1:] or TESTS:
    result[name] = TESTS[name]()
    for key, value in result[name].items():
        print(f"{name:6s} {key:34s} {json.dumps(value)}", flush=True)
print("renderer", rig.renderer())
finish()
