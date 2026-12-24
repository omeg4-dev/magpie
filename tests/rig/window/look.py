"""Opens every tab once and takes a picture of each: look.py [name]"""

from desk import grab, ground, keys, run, say
from PIL import Image


def shadow(w, name, x, y, width, height):
    """How dark the desktop is 6 px outside each side, in the middle and near both corners. The same along a side, or it has a gap."""
    im, d = Image.open(grab(name)).convert("L"), w.win.devicePixelRatio()
    at = lambda px, py: im.getpixel((round(px * d), round(py * d)))  # noqa: E731
    plain, sides = at(4, 4), []
    for spots in ([(x + k, y - 3) for k in (90, width / 2, width - 90)], [(x + k, y + height + 6) for k in (90, width / 2, width - 90)],
                  [(x - 6, y + k) for k in (110, height / 2, height - 110)], [(x + width + 6, y + k) for k in (110, height / 2, height - 110)]):
        sides.append([plain - at(*spot) for spot in spots])
    good = all(min(side) >= 3 and max(side) - min(side) <= 2 for side in sides)
    say(check="the shadow goes all the way round", ok=good, darker=sides)


def script(w):
    ground(w)
    yield 0.3
    w.open()
    yield 0.6
    r, left, top = w.panel.property("small"), w.win.property("leftGap") + 36, w.win.property("topGap") + 36
    shadow(w, "live-list", left + r.x(), top + r.y(), r.width(), r.height())
    for name in ("cards", "starred", "wall"):
        keys(w, "Tab")
        yield 0.8
        grab("live-" + name)
    shadow(w, "live-wall", left, top, *w.ui._large)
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
