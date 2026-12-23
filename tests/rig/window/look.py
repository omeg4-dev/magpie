"""Opens every tab once and takes a picture of each: look.py [name]"""

from desk import grab, keys, run, say


def script(w):
    w.open()
    yield 0.6
    grab("live-list")
    for name in ("cards", "starred", "wall"):
        keys(w, "Tab")
        yield 0.8
        grab("live-" + name)
    keys(w, "Space")
    yield 0.7
    grab("live-big")
    say(at=w.ui.shelf.at, total=len(w.ui.shelf.items), big=w.ui._big, frames=w.frames, screen=w.win.screen().name(), dpr=w.win.devicePixelRatio())
    keys(w, "Escape")
    yield 0.3
    say(big=w.ui._big, open=w.is_open)
    keys(w, "Escape")
    yield 0.3
    say(open=w.is_open, visible=w.win.isVisible())


run(script)
