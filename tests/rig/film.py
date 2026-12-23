"""The README's pictures: region, arrow, circle, Enter, on an invented desktop.

    tests/rig/run.sh film.py        writes demo frames and stills to the rig's out folder
"""

import atexit
import math
import os
import subprocess
import time

import gi
from PIL import Image, ImageDraw, ImageFilter

from rig import OUT, Gdk, Gesture, Gtk, Rig, finish, picture

gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gtk4LayerShell as Layer  # noqa: E402

W, H = 2560, 1440
rig = Rig()
e = rig.editor
s = 1.25


def desktop() -> str:
    im = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(im)
    for y in range(H):
        t = y / H
        d.line((0, y, W, y), fill=(int(38 + 60 * t), int(52 + 50 * t), int(84 + 30 * t)))
    page = picture(1500, 1000)
    shade = Image.new("RGBA", (W, H))
    ImageDraw.Draw(shade).rounded_rectangle((520, 230, 2040, 1240), 20, fill=(0, 0, 0, 130))
    im.paste(Image.new("RGB", (W, H)), mask=shade.filter(ImageFilter.GaussianBlur(30)).getchannel("A"))
    im.paste(page, (530, 220))
    path = f"{OUT}/desktop.png"
    im.save(path)
    return path


def point(x: float, y: float) -> None:
    """Move the nested session's own pointer (logical pixels)."""
    subprocess.run(["hyprctl", "dispatch", f"hl.dsp.cursor.move({{ x = {round(x)}, y = {round(y)} }})"],
                   stdout=subprocess.DEVNULL)


def glide(a, b, seconds=0.35, each=None):
    n = max(2, round(seconds * 40))
    for i in range(1, n + 1):
        t = i / n
        t = t * t * (3 - 2 * t)
        x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
        point(x, y)
        if each:
            each(x, y)
        rig.pump(0.012)


desk = Gtk.Window()
Layer.init_for_window(desk)
Layer.set_layer(desk, Layer.Layer.BACKGROUND)
Layer.set_exclusive_zone(desk, -1)
for edge in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
    Layer.set_anchor(desk, edge, True)
image = Gtk.Picture.new_for_filename(desktop())
image.set_content_fit(Gtk.ContentFit.FILL)
desk.set_child(image)
desk.present()
rig.pump(2.5)                       # the emoji sheet too
for tool in ("ellipse", "arrow"):
    e._set_tool(type(e.tool)(tool), force=True)
    e._set_style("swoosh")
point(300, 900)

film = f"{OUT}/film.mkv"
rec = subprocess.Popen(["wf-recorder", "-y", "-r", "50", "-c", "libx264rgb", "-p", "crf=0",
                        "-p", "preset=ultrafast", "-f", film], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
atexit.register(rec.kill)            # never leave a recorder behind
time.sleep(0.8)
rig.pump(0.6)
rig.shot.trigger("region")
rig.pump(0.5)
o = next(iter(rig.shot.overlays.values()))
a, b = (430, 182), (1622, 800)
glide((300, 900), a, 0.5)
g = Gesture(*a)
o._begin(g, *a)
glide(a, b, 0.9, lambda x, y: o._update(g, x - a[0], y - a[1]))
rig.pump(0.25)
o._end(g, b[0] - a[0], b[1] - a[1])
rig.until(lambda: e.get_mapped())
rig.pump(0.9)
x0, y0, _x, _y = (v / s for v in rig.widget_box(e.canvas))


def stroke(points) -> None:
    here = [e.view.to_screen(*p) for p in points]
    glide(stroke.at, (here[0][0] + x0, here[0][1] + y0), 0.45)
    g = Gesture(*here[0])
    e._drag_begin(g, *here[0])
    for x, y in here[1:]:
        point(x + x0, y + y0)
        e._drag_update(g, x - here[0][0], y - here[0][1])
        rig.pump(0.012)
    e._drag_end(g, here[-1][0] - here[0][0], here[-1][1] - here[0][1])
    stroke.at = (here[-1][0] + x0, here[-1][1] + y0)
    rig.pump(0.6)


stroke.at = b
rig.tool("arrow")
rig.pump(0.35)
n = 34
stroke([(950 - 575 * i / n, 660 - 355 * i / n - 170 * math.sin(math.pi * i / n)) for i in range(n + 1)])
rig.grim("still-editor.png")
rig.tool("ellipse")
rig.pump(0.35)
stroke([(162 + 172 * math.cos(-2.2 + 6.6 * i / 44), 284 + 56 * math.sin(-2.2 + 6.6 * i / 44))
        for i in range(45)])
rig.pump(0.7)
e.save()
rig.pump(1.0)
rec.send_signal(2)
for i in range(100):                # it only notices when the screen changes, so keep it changing
    if rec.poll() is not None:
        break
    point(300 + i % 2 * 40, 900)
    rig.pump(0.03)
subprocess.run(["wl-copy", "--clear"], timeout=5)      # ends the wl-copy that saving left serving
print("size", os.path.getsize(film))
finish()
