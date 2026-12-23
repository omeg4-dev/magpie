"""The live preview of a mark against the painted one: the last frame before the button
goes up and the first after. tests/rig/run.sh draft.py"""

import math

from PIL import Image, ImageChops

from rig import Gesture, Rig, finish, picture
from magpie.shot.shapes import STYLES

rig = Rig()
e = rig.editor
rig.open(picture(1400, 800))
for tool in ("arrow", "ellipse"):
    for style in STYLES:
        rig.tool(tool)
        e._set_style(style)
        pts = [(300 + 700 * i / 40, 600 - 260 * math.sin(math.pi * 0.8 * i / 40)) for i in range(41)]
        if tool == "ellipse":
            pts = [(300, 200), (700, 400), (1000, 600)]
        s = [e.view.to_screen(*p) for p in pts]
        g = Gesture(*s[0])
        e._drag_begin(g, *s[0])
        for x, y in s[1:]:
            e._drag_update(g, x - s[0][0], y - s[0][1])
        rig.pump(0.15)
        before = Image.open(rig.grim(f"draft-{tool}-{style}.png")).convert("RGB")
        e._drag_end(g, x - s[0][0], y - s[0][1])
        e._select(None)
        rig.pump(0.25)
        after = Image.open(rig.grim(f"final-{tool}-{style}.png")).convert("RGB")
        e._undo()
        box = rig.widget_box(e.canvas)
        d = ImageChops.difference(before.crop(box), after.crop(box))
        big = max(d.getchannel(c).point(lambda v: 255 * (v > 48)).histogram()[255] for c in "RGB")
        print(f"{tool:8s}{style:9s} largest {max(b for _a, b in d.getextrema()):3d}   pixels off by more than 48: {big}")
finish()
