"""What several threads share: the fonts of the emoji and the renderer of the marks. And the thumbnails that must not run beside a screenshot."""
import os
import threading
import time

import cairo
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from magpie.shot import emoji  # noqa: E402
from magpie.shot.model import Blur  # noqa: E402
from magpie.snap import emojis, marks  # noqa: E402


def test_glyphs_are_read_one_at_a_time():
    assert emoji.native.locked
    inside, most = [], []

    def read(platform, char):
        inside.append(1)
        most.append(len(inside))
        time.sleep(0.005)
        inside.pop()

    safe = emojis._one_at_a_time(read)
    threads = [threading.Thread(target=safe, args=(None, "x")) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert max(most) == 1


def test_the_font_lock_is_free_while_the_upscaler_works(monkeypatch, tmp_path):
    from magpie.shot import upscale

    platforms = emoji.available_platforms()
    if not platforms:
        return
    free = []

    def slow(glyph):
        free.append(emojis.FONTS.acquire(timeout=5))         # a thread another test left behind may have it for a moment
        if free[-1]:
            emojis.FONTS.release()
        return Image.new("RGBA", (8, 8))

    monkeypatch.setattr(upscale, "available", lambda: True)
    monkeypatch.setattr(upscale, "sharpen", slow)
    emoji.sharpen(platforms[0], "😀", root=tmp_path)
    assert free == [True]


def test_a_blur_on_another_thread_holds_nobody_up(monkeypatch):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 300)
    r = marks.Painting(surface)
    ready = Blur(p0=(0, 0), p1=(50, 50), strength=8.0)
    r.make_effect(ready)
    entered, go = threading.Event(), threading.Event()
    real = marks._effect

    def held(*args):
        entered.set()
        go.wait(5)
        return real(*args)

    monkeypatch.setattr(marks, "_effect", held)
    worker = threading.Thread(target=r.make_effect, args=(Blur(p0=(0, 0), p1=(400, 300), strength=8.0),))
    worker.start()
    assert entered.wait(5)
    begin = time.perf_counter()
    assert r.make_effect(ready) is not None and r.rough("blur", 8.0)
    assert time.perf_counter() - begin < 1.0 and not go.is_set() and worker.is_alive()
    go.set()
    worker.join()
    assert len(r._effects) == 2


def test_thumbnails_ahead_of_time_only_while_nothing_is_on_the_screen():
    wanted = []

    class Queue:
        def prefetch(self, chars):
            wanted.append(len(chars))

        def forget_queue(self):
            wanted.append("dropped")

    e = emojis.Emojis.__new__(emojis.Emojis)
    e.platform, e._resting, e._era, e._asked = type("P", (), {"id": "p"})(), True, 0, []
    e._queues = {"p": Queue()}
    e.recents = type("R", (), {"items": lambda self: []})()
    e.rest(False)
    e.prefetch()
    assert wanted == ["dropped"]
    e.rest(True)
    end = time.monotonic() + 5
    while len(wanted) < 2 and time.monotonic() < end:
        time.sleep(0.01)
    assert wanted[1] > 100
