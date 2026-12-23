"""Every shortcut, pressed for real with wtype, inside the nested session only."""

import json
import os
import subprocess

from rig import Rig, finish, picture

screens = json.loads(subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True).stdout)
assert [m["name"] for m in screens] == ["R1"], "not the nested session: no keys are sent"

from magpie.shot.model import Tool  # noqa: E402

rig = Rig()
e = rig.editor
failed = []


def key(*args: str) -> None:
    subprocess.run(["wtype", *args], check=True)
    rig.pump(0.09)


def check(name: str, ok) -> None:
    print(f"{'ok  ' if ok else 'FAIL'} {name}", flush=True)
    if not ok:
        failed.append(name)


def arrow():
    rig.tool("arrow")
    rig.drag([(100 + 10 * i, 400 - 5 * i) for i in range(30)])
    rig.pump(0.05)
    return e.doc.items[-1]


rig.open(picture(1000, 600))
check("opens without a tool", e.tool is Tool.SELECT)
rig.drag([(100, 100), (300, 300)])
check("a drag without a tool draws nothing", not e.doc.items)
for letter, tool in (("a", Tool.ARROW), ("l", Tool.LINE), ("r", Tool.RECT), ("o", Tool.ELLIPSE),
                     ("p", Tool.PEN), ("h", Tool.HIGHLIGHTER), ("t", Tool.TEXT), ("n", Tool.BADGE),
                     ("b", Tool.BLUR), ("x", Tool.PIXELATE), ("d", Tool.REDACT), ("c", Tool.CROP),
                     ("v", Tool.SELECT)):
    key(letter)
    check(f"{letter}: {tool.value}", e.tool is tool)
key("a")
first = e.styles["arrow"]
seen = [first]
for _ in range(5):
    key("a")
    seen.append(e.styles["arrow"])
check("a again: five styles, then round again", len(set(seen)) == 5 and seen[5] == seen[0])
key("e")
check("e: emoji list", e.picker_open)
key("-k", "Escape")
check("Esc closes only the emoji list", not e.picker_open and e.get_mapped())
key("v")

mark = arrow()
at = mark.p0
key("-k", "Right")
check("arrow key moves by 1", abs(mark.p0[0] - at[0] - 1) < 1e-6)
key("-M", "shift", "-k", "Down", "-m", "shift")
check("Shift + arrow key moves by 10", abs(mark.p0[1] - at[1] - 10) < 1e-6)
key("5")
check("5: fifth colour", e.color_index == 4 and tuple(mark.color[:3]) == tuple(e._color()[:3]))
key("1")
size = e.size_index
key("]")
check("]: bigger", e.size_index == size + 1)
key("[")
check("[: smaller", e.size_index == size)
key("-k", "Delete")
check("Delete", not e.doc.items)
key("-M", "ctrl", "z", "-m", "ctrl")
check("Ctrl+Z", len(e.doc.items) == 1)
key("-M", "ctrl", "y", "-m", "ctrl")
check("Ctrl+Y", not e.doc.items)
key("-M", "ctrl", "z", "-m", "ctrl")
key("-M", "ctrl", "-M", "shift", "z", "-m", "shift", "-m", "ctrl")
check("Ctrl+Shift+Z", not e.doc.items)
key("r")
key("f")
check("f: filled box", e.fill_button.get_active())
key("f")
zoom = e.view.percent
key("+")
check("+: closer", e.view.percent > zoom)
key("-k", "minus")
check("-: back", e.view.percent == zoom)
key("+")
key("0")
check("0: fits again", e.view.percent == zoom)
key("t")
rig.drag([(200, 200), (201, 201)])
rig.pump(0.1)
check("text: editing", e.editing is not None)
key("ab o1")
key("-k", "Return")
check("typing goes into the text, Enter only ends it",
      e.editing is None and e.get_mapped() and [getattr(i, "text", "") for i in e.doc.items][-1:] == ["ab o1"])
key("c")
rig.drag([(100, 100), (700, 500)])
key("-k", "Return")
rig.pump(0.2)
check("crop: Enter applies it", (round(e.doc.width), round(e.doc.height)) == (600, 400) and e.get_mapped())
key("c")
rig.drag([(50, 50), (300, 300)])
key("-k", "Escape")
check("crop: Esc drops only the box", e.get_mapped() and e._crop is None)
key("v")
e._open_more() if hasattr(e, "_open_more") else None
rig.pump(0.2)
check("More is open", e.more_open)
key("-k", "Escape")
check("Esc closes only More", not e.more_open and e.get_mapped())
saved = []
old = e._on_save
e._on_save = lambda *a: (saved.append(1), old(*a))
key("-k", "Return")
rig.pump(0.3)
check("Enter saves", saved and not e.get_mapped())
rig.open(picture(600, 400))
key("-k", "Escape")
rig.pump(0.2)
check("Esc closes, saves nothing", len(saved) == 1 and not e.get_mapped())
print("FAILED: " + ", ".join(failed) if failed else "all shortcuts work")
finish()
