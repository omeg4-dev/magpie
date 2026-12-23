"""Shared by the rig scripts: the screenshot tool in this process, inside the nested session.

The editor's own handlers are called directly, so the same script can measure an
old checkout and a new one. Nothing here can reach the real session: it refuses
to start unless the config is a throwaway one.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from magpie.shot import output  # noqa: E402

assert os.environ.get("RIG_OUT") and os.environ.get("MAGPIE_CONFIG"), "start me with run.sh"
OUT = os.environ["RIG_OUT"]

# Saving tells the real desktop not to announce the copy. From in here that would mute a real one.
output.IGNORE_FLAG = Path(OUT) / "ignore_clip_notify"

now = time.perf_counter


class Gesture:
    """Stands in for Gtk.GestureDrag: the handlers only ask it these two things."""

    def __init__(self, x: float, y: float, state: int = 0) -> None:
        self.at, self.state = (x, y), Gdk.ModifierType(state)

    def get_start_point(self):
        return (True, *self.at)

    def get_current_event_state(self):
        return self.state


class Rig:
    def __init__(self) -> None:
        from magpie.shot.session import Session

        self.app = Gtk.Application(application_id=None, flags=Gio.ApplicationFlags.NON_UNIQUE)
        self.app.register(None)
        self.app.hold()
        self.ctx = GLib.MainContext.default()
        self.shot = Session(self.app)
        self.app.shot = self.shot
        self.shot.warm()
        self.editor = self.shot._editor()
        self.monitor = Gdk.Display.get_default().get_monitors().get_item(0)
        self.pump(0.3)

    # -- the main loop --------------------------------------------------------

    def pump(self, seconds: float = 0.05) -> None:
        end = now() + seconds
        while now() < end:
            if not self.ctx.iteration(False):
                time.sleep(0.0005)

    def until(self, test, timeout: float = 5.0) -> bool:
        end = now() + timeout
        while not test():
            if now() > end:
                return False
            if not self.ctx.iteration(False):
                time.sleep(0.0002)
        return True

    # -- the editor -------------------------------------------------------------

    def open(self, image: Image.Image, wait: float = 0.5):
        from magpie.shot.grab import to_surface

        self.shot.state = "editor"
        self.editor.open(to_surface(image), self.monitor, 1.25, "rig")
        self.until(lambda: self.editor.get_mapped())
        self.pump(wait)
        return self.editor

    def close(self) -> None:
        self.editor.cancel()
        self.pump(0.12)

    def tool(self, name: str) -> None:
        from magpie.shot.model import Tool

        self.editor._set_tool(Tool(name), force=True)

    def drag(self, points, state: int = 0, each=None) -> None:
        """Drag through image points. `each(step)` is called after every move."""
        e = self.editor
        screen = [e.view.to_screen(*p) for p in points]
        sx, sy = screen[0]
        g = Gesture(sx, sy, state)
        e._drag_begin(g, sx, sy)
        for i, (x, y) in enumerate(screen[1:]):
            e._drag_update(g, x - sx, y - sy)
            if each:
                each(i)
        e._drag_end(g, screen[-1][0] - sx, screen[-1][1] - sy)

    def renderer(self) -> str:
        return type(self.editor.get_renderer()).__name__

    def grim(self, name: str, *args: str) -> str:
        path = f"{OUT}/{name}"
        subprocess.run(["grim", *args, path], check=True)
        return path

    def widget_box(self, widget) -> tuple[int, int, int, int]:
        """A widget's place on the output, in device pixels."""
        ok, r = widget.compute_bounds(self.editor)
        s = self.editor.get_surface().get_scale()
        return tuple(round(v * s) for v in (r.origin.x, r.origin.y,
                                            r.origin.x + r.size.width, r.origin.y + r.size.height))


def picture(w: int, h: int, dark: bool = False) -> Image.Image:
    """An invented page: headings, lines of text, boxes. Never anybody's screen."""
    bg, ink, soft = ((24, 26, 31), (220, 222, 228), (52, 56, 66)) if dark else \
                    ((250, 250, 252), (34, 36, 44), (222, 226, 234))
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    try:
        big = ImageFont.truetype("/usr/share/fonts/noto/NotoSans-Bold.ttf", 34)
        small = ImageFont.truetype("/usr/share/fonts/noto/NotoSans-Regular.ttf", 17)
    except OSError:
        big = small = ImageFont.load_default()
    d.rectangle((0, 0, w, 56), fill=soft)
    d.text((24, 6), "Bird watching weekly", font=big, fill=ink)
    words = ("The magpie on the balcony has found the silver spoon again and nobody is "
             "surprised except the owner of the spoon who had put it there to dry").split()
    y, i = 90, 0
    while y < h - 40:
        if (y // 26) % 9 == 0:
            d.rounded_rectangle((24, y, w - 24, min(h - 20, y + 120)), 12, fill=soft)
            d.text((44, y + 18), f"Sighting no. {y // 26}", font=big, fill=ink)
            y += 146
            continue
        x = 24
        while x < w - 160:
            word = words[i % len(words)]
            d.text((x, y), word, font=small, fill=ink)
            x += d.textlength(word + "  ", font=small)
            i += 1
        y += 26
    return im


def stats(ms: list[float]) -> dict:
    s = sorted(ms)
    at = lambda q: s[min(len(s) - 1, int(len(s) * q))]  # noqa: E731
    return {"n": len(s), "median": round(at(0.5), 2), "p95": round(at(0.95), 2), "max": round(s[-1], 2)}


def finish() -> None:
    sys.stdout.flush()
    os._exit(0)     # no teardown of GL or Vulkan in the way of a measurement
