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
    e._set_style("swoosh")
    rig.drag(bow(260, 560, 640, 330, 0.3))
    rig.pump(0.3)
    rig.grim("card-arrow.png")
    rig.close()


def sheet(dark=False):
    """All five styles: bowed, S, straight, short, and the ring of the same name."""
    from magpie.shot.model import Tool
    from magpie.shot.shapes import STYLES

    rig.open(picture(1500, 1060, dark))
    for i, style in enumerate(STYLES):
        y = 60 + 200 * i
        rig.tool("arrow")
        e._set_style(style)
        for path in (bow(50, y + 150, 390, y + 70, -0.28), swing(450, y + 120, 800, y + 60, 0.2),
                     [(860, y + 130), (1090, y + 50)], [(1140, y + 115), (1185, y + 75)]):
            rig.drag(path)
        rig.tool("ellipse")
        e._set_style(style)
        rig.drag(loop(1355, y + 90, 105, 66))
    e._set_tool(Tool.SELECT)
    e._select(None)
    rig.pump(0.4)
    rig.grim(f"sheet-{'dark' if dark else 'light'}.png")
    for tool in ("ellipse", "arrow"):
        rig.tool(tool)
        e._set_style("swoosh")
    rig.close()


ALL = {"card": card, "light": sheet, "dark": lambda: sheet(True)}
for name in sys.argv[1:] or ALL:
    ALL[name]()
finish()
