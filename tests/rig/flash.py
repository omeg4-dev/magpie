"""Region -> editor, filmed: the bare desktop must not show in between, and nothing
may be dimmed twice. The desktop is bright magenta."""

import os
import subprocess
import time

from rig import OUT, Gdk, Gtk, Rig, finish
from gi.repository import Gtk4LayerShell as Layer

rig = Rig()
css = Gtk.CssProvider()
css.load_from_string("window.magenta { background: #ff00ff; }")
Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), css, 900)
desk = Gtk.Window(css_classes=["magenta"])
Layer.init_for_window(desk)
Layer.set_layer(desk, Layer.Layer.BACKGROUND)
Layer.set_exclusive_zone(desk, -1)
for edge in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
    Layer.set_anchor(desk, edge, True)
desk.present()
rig.pump(0.4)
film = f"{OUT}/handover.mkv"
if os.path.exists(film):
    os.unlink(film)
rec = subprocess.Popen(["wf-recorder", "-y", "-D", "-r", "120", "-c", "libx264rgb", "-p", "crf=0",
                        "-p", "preset=ultrafast", "-F", "crop=64:64:20:20", "-f", film],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
rig.pump(1.0)
rounds = 5
for _ in range(rounds):
    rig.shot.trigger("region")
    rig.pump(0.5)
    rig.shot._on_region(0, (700, 400, 1900, 1100))
    rig.pump(0.6)
    rig.close()
    rig.pump(0.4)
rec.send_signal(2)
rec.wait()
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", film, "-vf", "scale=1:1:flags=area",
                      "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True).stdout
level = [raw[i] for i in range(0, len(raw), 3)]          # the red of a corner, frame by frame
bright = max(level)
runs = []                                               # (bright?, frames, lowest, highest)
for v in level:
    b = v > 0.9 * bright
    if runs and runs[-1][0] == b:
        runs[-1][1] += 1
        runs[-1][2], runs[-1][3] = min(runs[-1][2], v), max(runs[-1][3], v)
    else:
        runs.append([b, 1, v, v])
i = next((n for n, v in enumerate(level) if v < 200), 0)
print("first round", [v for v, w in zip(level[i:], [None] + level[i:]) if v != w][:14])
dark = [r for r in runs if not r[0]]
print("frames", len(level), "bright", bright, "dark stretches", len(dark), "expected", rounds)
print("levels", [(r[1], r[2], r[3]) for r in runs])
steady = all(high - low <= 3 for _b, _n, low, high in dark)
print("no flash, no blink" if len(dark) == rounds and steady else "FLASH")
finish()
