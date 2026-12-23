"""Pictures of the editor with invented content: tests/rig/run.sh look.py [name …]"""

import math
import sys

from rig import Rig, finish, picture

rig = Rig()
e = rig.editor


def bow(x0, y0, x1, y1, bend, n=40):
    """Points of a hand's arc from one place to another, `bend` of its length deep."""
    dx, dy = x1 - x0, y1 - y0
    return [(x0 + dx * i / n - dy * bend * math.sin(math.pi * i / n),
             y0 + dy * i / n + dx * bend * math.sin(math.pi * i / n)) for i in range(n + 1)]


def swing(x0, y0, x1, y1, bend, n=40):
    dx, dy = x1 - x0, y1 - y0
    return [(x0 + dx * i / n - dy * bend * math.sin(2 * math.pi * i / n),
             y0 + dy * i / n + dx * bend * math.sin(2 * math.pi * i / n)) for i in range(n + 1)]


def loop(cx, cy, a, b, turns=1.03, n=60):
    return [(cx + a * math.cos(-2 + 2 * math.pi * turns * i / n),
             cy + b * math.sin(-2 + 2 * math.pi * turns * i / n)) for i in range(n + 1)]


def card():
    rig.open(picture(1300, 760))
    rig.grim("card-empty.png")
    rig.tool("arrow")
    rig.drag(bow(260, 560, 640, 330, 0.3))
    rig.pump(0.3)
    rig.grim("card-arrow.png")
    rig.close()


def sheet(dark=False):
    from magpie.shot.shapes import STYLES

    rig.open(picture(1500, 900, dark))
    rig.tool("arrow")
    for i, style in enumerate(STYLES):
        y = 60 + 175 * i
        e._set_style(style)
        for path in (bow(60, y + 120, 380, y + 20, 0.3), swing(440, y + 110, 800, y + 30, 0.22),
                     [(860, y + 110), (1080, y + 40)], [(1130, y + 95), (1175, y + 60)]):
            rig.drag(path)
    rig.tool("ellipse")
    for i, style in enumerate(STYLES):
        y = 60 + 175 * i
        e._set_style(style)
        rig.drag(loop(1340, y + 70, 110, 62))
    e._set_tool(e.tool.__class__.SELECT)
    e._select(None)
    rig.pump(0.4)
    rig.grim(f"sheet-{'dark' if dark else 'light'}.png")
    from magpie.shot.model import Arrow
    print("marks", len(e.doc.items), [type(i).__name__ for i in e.doc.items if isinstance(i, Arrow)][:1])
    rig.close()


ALL = {"card": card, "light": sheet, "dark": lambda: sheet(True)}
for name in sys.argv[1:] or ALL:
    ALL[name]()
finish()
