"""What `../same.py` asks of the old editor, asked of this one: the view at 100 % against the saved file, for the ten styles and the
other marks, on a light and a dark page, in three colours. Prints the largest difference of any pixel."""
import ast
import math
from pathlib import Path

import cairo
from PIL import Image, ImageDraw, ImageFont

from board_common import Desk, check, difference, grim, move, p, run, the_file

from magpie.shot.shapes import STYLES

# The very page the old script draws (its module needs GTK to import, so only the function is taken).
_tree = ast.parse((Path(__file__).parent.parent / "rig.py").read_text())
exec(compile(ast.Module([n for n in _tree.body if isinstance(n, ast.FunctionDef) and n.name == "picture"], []), "rig.py", "exec"))

X0, Y0 = 300, 250


def as_surface(image):
    data = bytearray(image.convert("RGBA").tobytes("raw", "BGRA"))
    s = cairo.ImageSurface.create_for_data(data, cairo.FORMAT_ARGB32, image.width, image.height)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, image.width, image.height)
    ctx = cairo.Context(out)
    ctx.set_source_surface(s, 0, 0)
    ctx.paint()
    out.flush()
    return out


def script():
    board = p.board
    worst = 0
    cases = ((Desk("R1"), 300, 250, (2560, 1440), 1.25),
             (Desk("R2"), 200, 150, (1920, 1080), 1.0))

    def drag(desk, x0, y0, points):
        at = [((x0 + x) / desk.dpr, (y0 + y) / desk.dpr) for x, y in points]
        board.press(*at[0], 1, 0)
        for point in at[1:]:
            board.move(*point, 0)
            board.flush()
        board.release(*at[-1], 0)

    for n_case, (desk, x0, y0, room, dpr) in enumerate(cases, 1):
        p.snap.trigger("region", str(n_case))
        yield 0.3
        p.snap._chosen(desk.index, (x0, y0, 1500, 900))
        yield 0.5
        yield from move(desk, 40, room[1] - 40)

        for dark in (False, True):
            for colour in (0, 4, 6):                          # red, light blue, purple
                board.open(as_surface(picture(1500, 900, dark)), origin=(x0, y0), room=room, dpr=dpr)  # noqa: F821
                yield 0.3
                for tool, x in (("arrow", 60), ("ellipse", 700)):
                    for i, style in enumerate(STYLES):
                        board.setTool("select")
                        board.setTool(tool)
                        board.selected = None
                        board.setStyle(style) if board.subject == tool else None
                        board.styles[tool] = style
                        board.setColour(colour)
                        y = 40 + 165 * i
                        if tool == "arrow":
                            drag(desk, x0, y0, [(x + 14 * n, y + 130 - 0.55 * n * (30 - n) * 0.5 - 2 * n) for n in range(31)])
                        else:
                            drag(desk, x0, y0, [(x, y), (x + 120, y + 60), (x + 300.4, y + 130.7)])
                        yield 0.02
                for n, tool in enumerate(("rect", "line", "pen", "highlighter", "badge", "blur", "pixelate", "redact")):
                    board.setTool("select")
                    board.setTool(tool)
                    drag(desk, x0, y0, [(1100, 40 + 100 * n), (1200, 70 + 100 * n), (1400, 110 + 100 * n)])
                    yield 0.02
                board.setTool("select")
                board.setTool(board.tool) if board.tool != "select" else None
                board.selected = None
                board._dirty()
                yield 1.0
                name = f"board-same-{desk.name}-{'dark' if dark else 'light'}-{colour}.png"
                most, off, where = difference(grim(desk, name), the_file(), (x0, y0, 1500, 900))
                worst = max(worst, most)
                print(f"{desk.name} ({dpr}) {'dark ' if dark else 'light'} colour {colour}: zoom {board.zoom} largest {most}, pixels off by more than 3: {off}, where {where}"
                      f", marks {len(board.doc.items)}", flush=True)
        p.snap.cancel()
        yield 0.3
    print("largest difference", worst)
    check("view at 100 % against the file at 1.25 and 1.0 is no worse than the old editor's 7", worst <= 7, worst)


_ = math, Image, ImageDraw, ImageFont
run(script)
