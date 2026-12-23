"""The pictures of every state, from the invented store. usage: mockups.py OUT [dark|light|both]"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2] / "src")]
out = Path(sys.argv[1])
room = Path.home() / ".cache/claude-scratch/magpie/showroom"
os.environ.update(XDG_CACHE_HOME=str(room / "cache"), XDG_STATE_HOME=str(room / "state"), MAGPIE_CONFIG=str(room / "none.toml"))

from magpie.window import render  # noqa: E402

render.environment(1.25)
import showroom  # noqa: E402
from magpie.palette import DEFAULTS, Palette  # noqa: E402
from magpie.store import Store  # noqa: E402

if not (room / "store").exists():
    showroom.build(room)
work = room / "copy"
shutil.rmtree(work, ignore_errors=True)
shutil.copytree(room / "store", work)
DARK = Palette(primary="#b5cacf", surface="#121314", secondary="#c0c8ca", error="#ffb4ab", tertiary=DEFAULTS.tertiary, surface_lowest="#0d0e0f")
LIGHT = Palette(primary="#7a5470", surface="#fbf8fa", secondary="#6b5b67", error="#ba1a1a", tertiary="#80543f", surface_lowest="#ffffff")
which = sys.argv[2] if len(sys.argv) > 2 else "both"
studio = render.Studio(Store(work))
ui, panel = studio.ui, studio.panel


def at(kind: str) -> int:
    return next(n for n in range(len(ui.shelf.items)) if ui.row(n)["kind"] == kind)


for name, palette in (("dark", DARK), ("light", LIGHT)):
    if which not in (name, "both"):
        continue
    ui.dress(palette)
    studio.view.setColor("#51626a" if name == "dark" else "#c9bcc6")

    def shoot(title, **k):
        print(studio.shoot(out / f"{name}-{title}.png", **k))

    ui.setMode("clipboard")
    ui.setQuery("")
    for kind in ("sentence", "link", "code", "image"):
        ui.select(at(kind))
        shoot(f"list-{kind}")
    ui.setQuery("spoon silver")
    shoot("search")
    ui.setQuery("kingfisher teapot")
    shoot("empty")
    ui.setQuery("")
    ui.setMode("grid")
    ui.select(3)
    shoot("cards")
    ui.setMode("starred")
    shoot("starred")
    ui.setMode("screenshots")
    ui.select(6)
    shoot("wall")
    panel.setProperty("pulling", True)
    panel.setProperty("scrolled", 2600)
    shoot("wall-slider")
    panel.setProperty("pulling", False)
    month = ui.shelf.months()[130]
    ui.showMonth(*month)
    shoot("month")
    ui.showMonth(*month)
    ui.select(4)
    ui.setBig(True)
    shoot("big")
    ui.setBig(False)
for w in dict.fromkeys(studio.warnings):
    print("WARNING", w)
sys.stdout.flush()
os._exit(0)
