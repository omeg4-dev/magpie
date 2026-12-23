"""The editor's view at 100 % against the saved file, for all ten styles and the other
marks, on a light and a dark page. Prints the largest difference of any pixel."""

import io
import json
import subprocess

from PIL import Image, ImageChops

from rig import Rig, finish, picture
from magpie.shot.shapes import STYLES

rig = Rig()
e = rig.editor
worst = 0
for dark in (False, True):
    for k in (0, 4, 6):         # colours: red, light blue, purple
        rig.open(picture(1500, 900, dark))
        for tool, x in (("arrow", 60), ("ellipse", 700)):
            for i, style in enumerate(STYLES):
                rig.tool(tool)
                e._set_style(style)
                e._swatches[k].set_active(True)
                y = 40 + 165 * i
                if tool == "arrow":
                    rig.drag([(x + 14 * n, y + 130 - 0.55 * n * (30 - n) * 0.5 - 2 * n) for n in range(31)])
                else:
                    rig.drag([(x, y), (x + 120, y + 60), (x + 300.4, y + 130.7)])
        for n, tool in enumerate(("rect", "line", "pen", "highlighter", "badge", "blur", "pixelate", "redact")):
            rig.tool(tool)
            rig.drag([(1100, 40 + 100 * n), (1200, 70 + 100 * n), (1400, 110 + 100 * n)])
        e._select(None)
        e._set_tool(type(e.tool).SELECT)
        rig.pump(1.0)
        seen = Image.open(rig.grim(f"same-{'dark' if dark else 'light'}-{k}.png")).convert("RGB")
        x0, y0, _x1, _y1 = rig.widget_box(e.canvas)
        ox, oy = e.canvas.origin()
        s = e.canvas.device()
        at = (round(x0 + ox * s), round(y0 + oy * s))
        file = Image.open(io.BytesIO(e.renderer.export_png(e.doc.items))).convert("RGB")
        view = seen.crop((*at, at[0] + file.width, at[1] + file.height))
        d = ImageChops.difference(view, file)
        # The pointer is on the picture in the screenshot of it, and nowhere else.
        px, py = (round(v * s) for v in json.loads(subprocess.run(
            ["hyprctl", "-j", "cursorpos"], capture_output=True, text=True).stdout).values())
        d.paste(0, (px - at[0] - 24, py - at[1] - 24, px - at[0] + 24, py - at[1] + 24))
        most = max(b for _a, b in d.getextrema())
        worst = max(worst, most)
        off = sum(d.convert("L").histogram()[4:])
        print(f"{'dark ' if dark else 'light'} colour {k}: zoom {e.view.percent} largest {most}, "
              f"pixels off by more than 3: {off}, where {d.convert('L').point(lambda v: 255 * (v > 3)).getbbox()}")
        rig.close()
print("largest difference", worst)
finish()
