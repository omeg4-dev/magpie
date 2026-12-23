"""The GTK window on the planted store: how fast it opens and scrolls, how sharp a tile is, what it keeps in memory.

    tests/rig/window/run.sh old.py          inside the nested Hyprland (tests/rig/up.sh)

Its own handlers are called in its own process. The new window is measured with the same meaning of every number by
bench.py: "work" is what one frame costs on the thread that draws, "interval" is the time from frame to frame.
"""

import json
import os
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import GLib, Gtk  # noqa: E402
from measure import memory, sharpness, spread  # noqa: E402

from magpie.ui.app import MagpieApp  # noqa: E402
from magpie.ui.window import TILE_H, TILE_W  # noqa: E402

assert os.environ.get("MAGPIE_CONFIG") and os.environ.get("RIG_OUT"), "start me with run.sh"
OUT, now, ctx = os.environ["RIG_OUT"], time.perf_counter, GLib.MainContext.default()


def pump(seconds):
    end = now() + seconds
    while now() < end:
        if not ctx.iteration(False):
            time.sleep(0.0003)


def until(test, timeout=5.0):
    end = now() + timeout
    while not test() and now() < end:
        if not ctx.iteration(False):
            time.sleep(0.0002)
    return test()


app = MagpieApp()
app.register(None)
app.hold()
app._present(hidden=True)
pump(4.0)
w = app._window
said = {}


def preview_ready():
    child = w.preview_slot.get_first_child()
    return child is not None and w._preview_timeout == 0 and not w.thumbs._waiting


def opening(n=12):
    first, whole = [], []
    for _ in range(n):
        seen, state = [], {}

        def mapped(*_a):
            clock = w.get_frame_clock()
            state["c"] = (clock, clock.connect("after-paint", lambda *_: seen.append(now())))

        hid = w.connect("map", mapped)
        begin = now()
        app._on_view_action(None, GLib.Variant("s", "clipboard"))
        until(lambda: seen)
        first.append((seen[0] - begin) * 1e3)
        until(preview_ready)
        count = len(seen)
        until(lambda: len(seen) > count, 0.05)
        whole.append((seen[-1] - begin) * 1e3)
        state["c"][0].disconnect(state["c"][1])
        w.disconnect(hid)
        pump(0.15)
        w.close()
        pump(0.35)
    return {"first frame": spread(first[1:]), "with the preview": spread(whole[1:])}


def outside(n=8):
    """The same opening, timed on the monitor: from the handler to the first frame that shows the window."""
    from watch import Watch

    first, still = [], []
    for _ in range(n):
        watch = Watch(3, (640, 400, 1300, 760))
        pump(0.05)
        begin = now() * 1e3
        app._on_view_action(None, GLib.Variant("s", "clipboard"))
        pump(0.5)
        seen = [(t - begin, c) for t, c, _ in watch.frames() if t > begin and c > 2000]
        first.append(seen[0][0])
        still.append(seen[-1][0])
        w.close()
        pump(0.35)
    return {"on the monitor": spread(first), "standing still": spread(still)}


def scrolling(step=26):
    """The largest month of the folder, as fast as a hard flick, once cold and once warm."""
    app._on_view_action(None, GLib.Variant("s", "screenshots"))
    pump(0.6)
    month = max(w.browse.months(), key=lambda m: m.count)
    w._on_month(month.key)
    pump(0.5)
    out = {"entries in the month": month.count}
    for name in ("cold", "warm"):
        bar, clock = w.scroller.get_vadjustment(), w.get_frame_clock()
        bar.set_value(0)
        pump(0.3)
        work, times, mark = [], [], {}
        ids = [clock.connect("before-paint", lambda *_: mark.__setitem__("t", now())),
               clock.connect("after-paint", lambda *_: (work.append((now() - mark["t"]) * 1e3), times.append(now())))]
        way = [step, 0]

        def tick(*_):
            top = bar.get_upper() - bar.get_page_size()
            if bar.get_value() >= top or bar.get_value() <= 0 and way[1]:
                way[0] = -way[0]
            way[1] += 1
            bar.set_value(bar.get_value() + way[0])
            return way[1] < 400

        w.add_tick_callback(tick)
        until(lambda: way[1] >= 400, 12)
        for i in ids:
            clock.disconnect(i)
        gaps = [(b - a) * 1e3 for a, b in zip(times, times[1:])]
        out[name] = {"work": spread(work), "interval": spread(gaps)}
    w.close()
    pump(0.3)
    return out


def sharp():
    """A tile of the gallery against the best that its box of screen pixels could show."""
    app._on_view_action(None, GLib.Variant("s", "screenshots"))
    month = max(w.browse.months(), key=lambda m: m.count)
    w._on_month(month.key)
    pump(1.5)
    subprocess.run(["grim", f"{OUT}/old-tiles.png"], check=True)
    tiles = []

    def walk(widget):
        if type(widget).__name__ == "Tile" and widget.get_mapped():
            tiles.append(widget)
        child = widget.get_first_child()
        while child:
            walk(child)
            child = child.get_next_sibling()

    walk(w)
    scale = w.get_surface().get_scale()
    screen = json.loads(subprocess.run(["hyprctl", "-j", "layers"], capture_output=True, text=True).stdout)
    layer = next(x for m in screen.values() for l in m["levels"].values() for x in l if x["namespace"] == "magpie")
    by_id = {e.id: e for e in w.browse.entries()}
    got = []
    for t in tiles:
        ok, r = t.card.compute_bounds(w)
        x, y = (layer["x"] + r.origin.x) * scale, (layer["y"] + r.origin.y) * scale
        entry = by_id.get(t._entry_id)
        if entry is None or r.origin.y < 200 or r.origin.y + TILE_H > w.get_height() - 40:
            continue
        got.append(sharpness(f"{OUT}/old-tiles.png", (x, y, r.size.width * scale, r.size.height * scale), entry.path, cover=True, inset=16))
    got = [g for g in got if g]
    w.close()
    pump(0.3)
    return {"tile": f"{TILE_W}x{TILE_H} logical", "tiles": len(got), "detail kept": round(sum(got) / len(got), 3)}


def everything():
    """Scroll through what can be reached in every tab, then rest and look at the memory."""
    before = memory(os.getpid())
    for mode in ("clipboard", "grid", "starred", "screenshots"):
        app._on_view_action(None, GLib.Variant("s", mode))
        pump(0.3)
        for _ in range(400):
            bar = w.scroller.get_vadjustment()
            top = bar.get_upper() - bar.get_page_size()
            if bar.get_value() >= top - 1 and not w.browse.more():
                break
            bar.set_value(min(top, bar.get_value() + bar.get_page_size() * 0.8))
            pump(0.02)
        said[f"reached in {mode}"] = f"{len(w.browse.entries())} of {w.browse.total()}"
    w.close()
    pump(3.0)
    return {"warm": before, "after everything": memory(os.getpid())}


for name, act in (("open", opening), ("screen", outside), ("scroll", scrolling), ("sharp", sharp), ("memory", everything)):
    if len(sys.argv) < 2 or name in sys.argv[1:]:
        for key, value in act().items():
            print(f"{name:7s} {key:22s} {json.dumps(value)}", flush=True)
for key, value in said.items():
    print(f"{'reach':7s} {key:28s} {value}")
sys.stdout.flush()
os._exit(0)
