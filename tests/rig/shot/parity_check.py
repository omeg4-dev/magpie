"""Everything the old screenshot tool can do, done to the new one with real keys and a real pointer. PASS or FAIL per item.

    tests/rig/shot/run.sh parity_check.py

Uses both `Hand` (real Wayland virtual keyboard with German `de` scancodes/keymap + pointer) and `wtype` (under `us` layout),
switching Hyprland's `input.kb_layout` between `de` and `us`, on both R1 (1.25x) and R2 (1.0x).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.shot import emoji, prefs, upscale  # noqa: E402
from magpie.shot.model import PALETTE, Arrow, Badge, Ellipse, Text  # noqa: E402
from magpie.snap import app as program  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6 import QtCore, QtQuick  # noqa: E402
from pointer import Pointer  # noqa: E402
from stopwatch import KEYS, Hand  # noqa: E402

OUT = Path(os.environ["RIG_OUT"])
SIG = os.environ["HYPRLAND_INSTANCE_SIGNATURE"]

# Fast deterministic fake upscaler for U / Shift+U parity checks without stalling the GPU.
REAL_UPSCALE = shutil.which(upscale.BINARY) is not None
FAKE_UPSCALER = OUT / "fake-esrgan-parity"
FAKE_UPSCALER.write_text(
    "#!/usr/bin/env python3\n"
    "import sys, time\n"
    "from PIL import Image\n"
    "a = dict(zip(sys.argv[1::2], sys.argv[2::2]))\n"
    "for p in (20, 70):\n"
    "    print(f'{p}.00%', file=sys.stderr, flush=True); time.sleep(0.08)\n"
    "im = Image.open(a['-i']); im.resize((im.width * 4, im.height * 4)).save(a['-o'])\n"
)
FAKE_UPSCALER.chmod(0o755)
upscale.binary = lambda: str(FAKE_UPSCALER)

EV = {"AltGr": 100, "+": 27, "-": 53, "KP_Plus": 78, "KP_Minus": 74, "KP_0": 82, "KP_Enter": 96, "NumLock": 69}

program.lean()
p = program.Program()
pointer = Pointer()
hand = Hand()
bad, total, serial = [], [0], [0]


def check(name, ok, *more):
    total[0] += 1
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def hypr(*words):
    return subprocess.run(["hyprctl", "-i", SIG, *words], capture_output=True, text=True, timeout=10).stdout


def set_layout(layout: str):
    hypr("eval", f'hl.config({{ input = {{ kb_layout = "{layout}" }} }})')


def wtype(*args):
    subprocess.run(["wtype", *args], check=True, timeout=10)


def key(name, *mods):
    wtype(*[a for m in mods for a in ("-M", m)], "-k", name, *[a for m in mods for a in ("-m", m)])


def held(flag, off, name, ms=900):
    return subprocess.Popen(["wtype", flag, name, "-s", str(ms), off, name])


def htap(name: str, *mods: str):
    """Real key chord through Hand (German `de` virtual keyboard)."""
    def code(n):
        return KEYS[n] if n in KEYS else EV[n]

    cmds = [f"k {code(m)} 1" for m in mods] + [f"t {code(name)}"] + [f"k {code(m)} 0" for m in reversed(mods)]
    hand.do(*cmds)


def hhold(name: str, down: bool):
    code = KEYS[name] if name in KEYS else EV[name]
    hand.do(f"k {code} {1 if down else 0}")


def files():
    return sorted(os.path.join(d, f) for d, _, fs in os.walk(os.environ["RIG_SHOTS"]) for f in fs if f.endswith(".png"))


def find(name, item=None):
    item = item or p.snap.editor
    if item.objectName() == name:
        return item
    for child in item.childItems():
        found = find(name, child)
        if found is not None:
            return found
    return None


def rect_of(name):
    item = find(name)
    a = item.mapToScene(QtCore.QPointF(0, 0))
    b = item.mapToScene(QtCore.QPointF(item.width(), item.height()))
    g = p.snap.active.screen.geometry()
    return g.x() + a.x(), g.y() + a.y(), b.x() - a.x(), b.y() - a.y()


def click_item(name):
    x, y, w, h = rect_of(name)
    pointer.send(f"m {x + w / 2:.1f} {y + h / 2:.1f}", "b")


def origin():
    g = p.snap.active.screen.geometry()
    return g.x(), g.y()


def at(px, py):
    """A point of the picture, as a pointer command."""
    v, (ox, oy), dpr = p.board.view, origin(), p.snap.active.dpr
    return f"m {ox + (v.ox + px * v.scale) / dpr:.1f} {oy + (v.oy + py * v.scale) / dpr:.1f}"


def drag(a, b, steps=10):
    pointer.send(at(*a), "d", *[at(a[0] + (b[0] - a[0]) * n / steps, a[1] + (b[1] - a[1]) * n / steps) for n in range(1, steps + 1)], "u")


def open_(mon="R1", box=(500, 300, 900, 600)):
    serial[0] += 1
    if p.snap.phase != "idle":
        p.board.cancel()
        yield 0.25
    p.snap.trigger("region", f"p{serial[0]}")
    for _ in range(40):
        if p.snap.phase == "choose":
            break
        yield 0.05
    p.snap._chosen(next(s.index for s in p.snap.stages if s.name == mon), box)


def clear():
    b = p.board
    b.finishText()
    b.doc.items.clear()
    b.selected = None
    b._dirty()


def park():
    ox, oy = origin()
    pointer.send(f"m {ox + 20} {oy + 20}")


# -- 1. Modes, socket2, deduplication -----------------------------------------------------------------------

def modes():
    # Hyprland socket2 event triggers region, and duplicate press id via trigger is ignored
    hypr("eval", 'hl.dispatch(hl.dsp.event("magpie-shot,sock-1,region"))')
    yield 0.45
    check("socket2 event starts choosing", p.snap.phase == "choose", p.snap.phase)
    p.snap.trigger("region", "sock-1")
    yield 0.1
    check("same press id counted once", p.snap.phase == "choose")
    # Triggering region again with a new press id while choosing cancels
    p.snap.trigger("region", "sock-2")
    yield 0.35
    check("retrigger while choosing cancels", p.snap.phase == "idle", p.snap.phase)

    for mode in ("monitor", "all"):
        serial[0] += 1
        p.snap.trigger(mode, f"m{serial[0]}")
        yield 0.65
        check(f"mode {mode} goes straight to the editor", p.snap.phase == "edit", p.snap.phase)
        if mode == "all":
            check("all mode composes both monitors (4960x1440)", (p.board.picW, p.board.picH) == (4960, 1440), p.board.picW, p.board.picH)
        htap("Esc")
        yield 0.4

    have = files()
    p.snap.trigger("monitor:now", "now1")
    yield 1.4
    now_files = [f for f in files() if f not in have]
    check("monitor:now saves at once without editor", len(now_files) == 1 and p.snap.phase == "idle")

    have = files()
    p.snap.trigger("all:now", "now2")
    yield 1.4
    all_files = [f for f in files() if f not in have]
    im = Image.open(all_files[0]) if all_files else None
    check("all:now saves full layout (4960x1440) without editor", im is not None and im.size == (4960, 1440) and p.snap.phase == "idle",
          im and im.size)


# -- 2. Choosing on R1 (1.25x) and R2 (1.0x) ---------------------------------------------------------------

def choosing():
    def start():
        serial[0] += 1
        p.snap.trigger("region", f"c{serial[0]}")

    for mon in ("R1", "R2"):
        s = next(s for s in p.snap.stages if s.name == mon)
        g = s.screen.geometry()
        start(); yield 0.5
        pointer.send(f"m {g.x() + 200} {g.y() + 200}", "d", f"m {g.x() + 300} {g.y() + 260}", f"m {g.x() + 400} {g.y() + 320}", "u")
        yield 0.5
        dpr = p.snap.active.dpr if p.snap.active else 1
        check(f"{mon}: dragging chooses a region", p.snap.phase == "edit" and (p.board.picW, p.board.picH) == (round(200 * dpr), round(120 * dpr)),
              p.board.picW, p.board.picH)
        htap("Esc"); yield 0.4

        start(); yield 0.5
        pointer.send(f"m {g.x() + 500} {g.y() + 400}"); yield 0.2
        hhold("Return", True); yield 0.08
        check(f"{mon}: Enter held down does not act yet", p.snap.phase == "choose", p.snap.phase)
        hhold("Return", False); yield 0.5
        check(f"{mon}: Enter on release takes that monitor", p.snap.phase == "edit" and p.board.picW == p.snap.active.shot.pw, p.board.picW)
        htap("Esc"); yield 0.4

    # Keypad Enter on release takes monitor
    s0 = next(s for s in p.snap.stages if s.name == "R1")
    g0 = s0.screen.geometry()
    start(); yield 0.5
    pointer.send(f"m {g0.x() + 400} {g0.y() + 400}"); yield 0.2
    htap("KP_Enter"); yield 0.5
    check("choose: KP_Enter takes monitor", p.snap.phase == "edit" and p.board.picW == s0.shot.pw, p.snap.phase, p.board.picW)
    htap("Esc"); yield 0.4

    # Drag backwards normalizes; click on empty (< 4 px) stays in choose
    start(); yield 0.5
    wins0 = p.choose.side(0).windows
    empty = next(((x, y) for x in range(10, 2040, 25) for y in range(10, 1140, 25)
                  if not any(w.x <= x < w.x + w.width and w.y <= y < w.y + w.height for w in wins0)), (4, 4))
    pointer.send(f"m {empty[0]} {empty[1]}", "d", f"m {empty[0] + 1} {empty[1] + 1}", "u"); yield 0.3
    check("choose: tiny click on empty stays in choose", p.snap.phase == "choose", p.snap.phase)
    pointer.send("m 600 450", "d", "m 400 350", "u"); yield 0.5
    check("choose: drag backwards normalizes", p.snap.phase == "edit" and p.board.picW == 250 and p.board.picH in (124, 125),
          p.snap.phase, p.board.picW, p.board.picH)
    htap("Esc"); yield 0.4

    # Window hover + click
    start(); yield 0.5
    side = p.choose.side(0)
    win = side.windows[0] if side.windows else None
    if win is not None:
        pointer.send(f"m {win.x + win.width / 2} {win.y + win.height / 2}"); yield 0.3
        shown = (side.bx, side.by, side.bw, side.bh)
        pointer.send("b"); yield 0.5
        check("a click takes the window under the pointer", p.snap.phase == "edit" and (p.board.picW, p.board.picH) == shown[2:],
              shown, p.board.picW, p.board.picH)
    htap("Esc"); yield 0.4                                # a second press of the key would close it, not start anew

    # Colour picker C, nudge arrows, Space move, Shift square, Esc cancel on release
    start(); yield 0.5
    pointer.send("m 300 300"); yield 0.3
    colour = p.choose.side(0).colour
    htap("c"); yield 0.3
    clip = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, errors="replace", timeout=5).stdout
    check("C copies the colour under the pointer", clip == colour and colour.startswith("#"), clip, colour)

    pointer.send("m 200 200", "d", "m 400 300"); yield 0.25
    s0 = p.choose.side(0)
    was = (s0.bx, s0.by, s0.bw, s0.bh)
    htap("Right"); htap("Down", "Shift"); yield 0.25
    now = (s0.bx, s0.by, s0.bw, s0.bh)
    check("arrow keys nudge the dragged box (Shift 10)", (now[2] - was[2], now[3] - was[3]) == (1, 10), was, now)

    hhold("Space", True); yield 0.15
    pointer.send("m 440 330"); yield 0.25
    moved = (s0.bx, s0.by, s0.bw, s0.bh)
    check("Space moves the box while dragging", all(abs(a - b) <= 1 for a, b in zip(moved[2:], now[2:])) and moved[:2] != now[:2], now, moved)
    hhold("Space", False); yield 0.1

    hhold("Shift", True); yield 0.15
    pointer.send("m 500 340"); yield 0.25
    check("Shift makes the box square", s0.bw == s0.bh, s0.bw, s0.bh)
    hhold("Shift", False)
    pointer.send("u"); yield 0.4
    htap("Esc"); yield 0.4

    # Esc cancels on release, not press
    start(); yield 0.4
    hhold("Esc", True); yield 0.08
    check("choose: Esc held down does not cancel yet", p.snap.phase == "choose", p.snap.phase)
    hhold("Esc", False); yield 0.4
    check("Esc cancels choosing on release", p.snap.phase == "idle", p.snap.phase)


# -- 3. Editing tools, gestures, text, crop, popups, upscale ------------------------------------------------

def editing():
    b = p.board
    yield from open_("R1")
    yield 0.6
    park()

    check("opens with no tool (select)", b.tool == "select", b.tool)
    for letter, tool in zip("alroph tnbxdcv".replace(" ", ""),
                            ("arrow", "line", "rect", "ellipse", "pen", "highlighter", "text", "badge",
                             "blur", "pixelate", "redact", "crop", "select")):
        htap(letter)
        yield 0.1
        check(f"key {letter.upper()} takes {tool}", b.tool == tool, b.tool)

    # Default colours for highlighter (2) and redact (8), per-tool colour memory
    htap("h"); yield 0.1
    check("highlighter defaults to yellow (2)", b.colour == 2, b.colour)
    htap("5"); yield 0.1
    htap("d"); yield 0.1
    check("redact defaults to black (8)", b.colour == 8, b.colour)
    htap("h"); yield 0.1
    check("per-tool colour remembered in session", b.colour == 4, b.colour)

    # Clicking tool button puts it down
    click_item("tool-arrow"); yield 0.2
    ok_on = b.tool == "arrow"
    click_item("tool-arrow"); yield 0.2
    check("clicking active tool button puts it down", ok_on and b.tool == "select", b.tool)

    # Draw all drag tools + Pen single-click dot + right-click no-op
    for tool in ("arrow", "line", "rect", "ellipse", "pen", "highlighter", "blur", "pixelate", "redact"):
        clear()
        b.setTool("select"); b.setTool(tool)
        yield 0.1
        drag((200, 150), (500, 350))
        yield 0.3
        check(f"drag draws {tool}", [i.kind for i in b.doc.items] == [tool], [i.kind for i in b.doc.items])

    clear(); b.setTool("pen"); yield 0.1
    pointer.send(at(250, 250), "b"); yield 0.25
    check("Pen click leaves a 1-point dot", len(b.doc.items) == 1 and len(b.doc.items[0].points) == 1, len(b.doc.items))
    # Right click does nothing
    b.press(350, 250, 2, 0); b.release(350, 250, 0)
    check("right click does nothing", len(b.doc.items) == 1, len(b.doc.items))

    for tool in ("rect", "arrow"):
        clear(); b.setTool("select"); b.setTool(tool)
        drag((200, 150), (201, 151), 2)
        yield 0.25
        check(f"a tiny {tool} drag leaves nothing", not b.doc.items, len(b.doc.items))

    # Shift constraints while drawing
    for tool in ("rect", "ellipse", "line", "arrow"):
        clear(); b.setTool("select"); b.setTool(tool)
        hhold("Shift", True); yield 0.1
        drag((200, 150), (500, 250)); yield 0.15
        hhold("Shift", False); yield 0.25
        i = b.doc.items[0] if b.doc.items else None
        w, ht = (abs(i.p1[0] - i.p0[0]), abs(i.p1[1] - i.p0[1])) if i else (0, 1)
        ok = abs(w - ht) < 2 if tool in ("rect", "ellipse") else (ht < 2 or abs(w - ht) < 2)
        check(f"Shift constrains {tool}", i is not None and ok, round(w), round(ht))

    # Badges: count 1 2 3, follow while held, renumber after delete
    clear(); b.setTool("select"); b.setTool("badge")
    for x in (200, 300, 400):
        pointer.send(at(x, 200), "b")
        yield 0.35
    check("badges count 1 2 3", [i.n for i in b.doc.items] == [1, 2, 3], [getattr(i, "n", None) for i in b.doc.items])
    # Drag badge while placing
    pointer.send(at(500, 200), "d", at(560, 240), "u"); yield 0.3
    check("badge follows pointer while held", b.doc.items[-1].n == 4 and abs(b.doc.items[-1].x - 560) < 3,
          b.doc.items[-1].n, b.doc.items[-1].x)

    # Layer order: clicking lower overlapping rect raises it to top
    clear(); b.setTool("rect")
    drag((150, 150), (350, 300)); yield 0.25
    drag((200, 180), (400, 330)); yield 0.25
    r1 = b.doc.items[0]
    htap("v"); yield 0.1
    pointer.send(at(160, 200), "b"); yield 0.25
    check("Select click raises lower item to top", b.doc.items[-1] is r1 and b.selected is r1)

    # Text editing: type, Shift+Enter newline, Enter finish, double-click, Esc finish, click outside, empty removed
    clear(); htap("t"); yield 0.15
    pointer.send(at(200, 200), "b"); yield 0.25
    hand.do(Hand.tap("a"), Hand.tap("b"))
    htap("Return", "Shift")
    hand.do(Hand.tap("c"), Hand.tap("d"))
    yield 0.25
    htap("Return"); yield 0.25
    texts = [i.text for i in b.doc.items]
    check("text: type, Shift+Enter new line, Enter finishes without saving", texts == ["ab\ncd"] and p.snap.phase == "edit", texts, p.snap.phase)

    b.setTool("select")
    i = b.doc.items[0]
    yield 0.5
    pointer.send(at(i.x + 8, i.y + 8), "b", "b"); yield 0.35
    check("double click edits a text", b.editing is not None)
    htap("Escape" if "Escape" in KEYS else "Esc"); yield 0.25
    check("Esc ends text editing only", b.editing is None and p.snap.phase == "edit" and len(b.doc.items) == 1)

    clear(); b.setTool("text")
    pointer.send(at(300, 300), "b"); yield 0.25
    htap("Esc"); yield 0.25
    check("an empty text leaves nothing", not b.doc.items and p.snap.phase == "edit")

    # Select move, handles, arrow nudge, Delete, Backspace, 1-9, F, styles, prefs
    clear(); b.setTool("rect"); drag((200, 150), (500, 350)); yield 0.3
    htap("v"); yield 0.1
    if b.selected is None:
        b._select(b.doc.items[0])
    for name, mods, d in (("Left", (), (-1, 0)), ("Down", ("Shift",), (0, 10))):
        before = b.doc.items[0].p0
        htap(name, *mods); yield 0.2
        now = b.doc.items[0].p0
        check(f"arrow key {'Shift+' if mods else ''}{name} nudges {abs(sum(d))}", (round(now[0] - before[0]), round(now[1] - before[1])) == d, now)
    before = b.doc.items[0].p0
    drag((now[0], now[1] + 80), (now[0] + 60, now[1] + 120)); yield 0.3
    moved = b.doc.items[0].p0
    check("drag moves a mark with no tool", abs(moved[0] - before[0] - 60) < 3, before, moved)
    p1 = b.doc.items[0].p1
    drag(p1, (p1[0] + 80, p1[1] + 40)); yield 0.3
    check("a handle resizes the selected mark", b.doc.items[0].p1[0] - p1[0] > 60, p1, b.doc.items[0].p1)

    # Arrow mid handle bends curve
    clear(); htap("a"); yield 0.1
    drag((200, 300), (600, 300)); yield 0.3
    arr = b.doc.items[0]
    mid = arr.handles()["mid"]
    drag(mid, (mid[0], mid[1] - 80)); yield 0.3
    check("arrow mid handle bends curve", abs(arr.curve.at(0.5)[1] - (mid[1] - 80)) < 4, arr.curve.at(0.5))

    for n in range(1, 10):
        htap(str(n)); yield 0.08
        if b.colour != n - 1:
            break
    check("keys 1-9 set the colour", b.colour == 8, b.colour)

    clear(); htap("r"); yield 0.1; drag((200, 150), (500, 350)); yield 0.25
    htap("f"); yield 0.15
    check("F fills", b.fill and b.doc.items[0].fill)
    htap("Delete"); yield 0.2
    check("Delete removes the selected mark", not b.doc.items)
    htap("z", "Ctrl"); yield 0.2
    b.setTool("select"); pointer.send(at(200, 250), "b"); yield 0.25      # undo selects nothing, in the old tool too
    htap("Backspace"); yield 0.2
    check("BackSpace removes the selected mark", not b.doc.items)

    for tool, letter in (("arrow", "a"), ("ellipse", "o")):
        clear(); b.setTool("select"); htap(letter); yield 0.1
        first = b.style
        htap(letter); yield 0.15
        check(f"{letter.upper()} again takes the next {tool} style", b.style != first and b.tool == tool, first, b.style)

    # Wheel zoom, Space+drag pan, middle drag pan
    clear(); b.setTool("select")
    z = b.zoom
    pointer.send(at(450, 300), "w -1"); yield 0.25
    w1 = b.zoom
    check("wheel zooms", w1 != z, z, w1)
    if w1 < z:
        pointer.send("w 2"); yield 0.25
    ox = (b.view.ox, b.view.oy)
    hhold("Space", True); yield 0.15
    drag((450, 300), (350, 250)); yield 0.35
    hhold("Space", False); yield 0.15
    check("Space+drag pans", (b.view.ox, b.view.oy) != ox and not b.doc.items, ox, (b.view.ox, b.view.oy))
    b.fit(); yield 0.35
    ox = (b.view.ox, b.view.oy)
    cx, cy = 900 / 1.25, 600 / 1.25
    b.press(cx, cy, int(QtCore.Qt.MouseButton.MiddleButton.value), 0)
    b.move(cx - 40, cy - 30, 0)
    b.release(cx - 40, cy - 30, 0)
    check("middle drag pans", (b.view.ox, b.view.oy) != ox)
    b.fit(); yield 0.35

    # Crop: Esc drops, Enter applies, Ctrl+Z undoes, double-click applies
    htap("c"); yield 0.15
    drag((100, 100), (500, 400)); yield 0.3
    htap("Esc"); yield 0.25
    check("Esc drops the crop box only", not b.cropping and p.snap.phase == "edit" and b.picW == 900)
    htap("c"); drag((100, 100), (500, 400)); yield 0.3
    htap("Return"); yield 0.35
    check("Enter applies the crop, nothing saved yet", p.snap.phase == "edit" and abs(b.picW - 400) < 3, b.picW, p.snap.phase)
    htap("z", "Ctrl"); yield 0.35
    check("Ctrl+Z undoes the crop", b.picW == 900, b.picW)
    htap("c"); drag((100, 100), (500, 400)); yield 0.45
    pointer.send(at(300, 250), "b", "b"); yield 0.4
    check("double click applies the crop", abs(b.picW - 400) < 3, b.picW)
    b.undo(); yield 0.3

    # In-place edge pulling
    htap("v"); yield 0.1; b.selected = None; b._dirty()
    ox_before, w_before = b.frameRect.x(), b.picW
    drag((-2, 200), (-82, 200)); yield 0.35
    check("in-place: pulling left edge expands cut-out", b.picW > w_before and b.frameRect.x() < ox_before, w_before, b.picW)
    htap("z", "Ctrl"); yield 0.3
    check("Ctrl+Z undoes pulled edge", b.picW == w_before, b.picW)

    # More popup: Esc closes only More; Enter closes More ONLY (check against old editor.py:1430!)
    click_item("tool-more"); yield 0.35
    check("More button opens More popup", p.tools.popup == "more", p.tools.popup)
    htap("Esc"); yield 0.25
    check("Esc closes More popup only", p.tools.popup == "" and p.snap.phase == "edit", p.tools.popup, p.snap.phase)

    click_item("tool-more"); yield 0.35
    htap("Return"); yield 0.5
    check("Enter while More is open closes More without saving", p.tools.popup == "" and p.snap.phase == "edit",
          p.tools.popup, p.snap.phase)
    if p.snap.phase != "edit":
        yield from open_("R1"); yield 0.5; park()

    # Emoji picker: E opens, search, arrow+Enter picks, recent first, platform persistence, Esc closes only picker
    b.setTool("select")
    htap("e"); yield 0.5
    check("E opens the emoji picker with search focused", p.tools.popup == "emoji" and find("emojiSearch").property("activeFocus"), p.tools.popup)
    hand.do(*[Hand.tap(c) for c in "fire"]); yield 0.45
    check("emoji: typing searches", p.tools.emoji_.query == "fire" and "🔥" in p.tools.emoji_.chars[:5], p.tools.emoji_.chars[:5])
    htap("Return"); yield 0.45
    check("emoji: Enter places sticker without saving", p.snap.phase == "edit" and len(b.doc.items) == 1 and p.tools.popup == "",
          p.snap.phase, len(b.doc.items))
    htap("e"); yield 0.45
    check("emoji: reopens on recent group", p.tools.emoji_.groupName == "recent" and "🔥" in p.tools.emoji_.chars,
          p.tools.emoji_.groupName)
    ids = [x["id"] for x in p.tools.emoji_.platformList]
    if len(ids) > 1:
        click_item("platform-" + ids[1]); yield 0.4
        check("emoji: platform switched and remembered", p.tools.emoji_.platformId == ids[1] and prefs.get("platform") == ids[1])
        click_item("platform-" + ids[0]); yield 0.25
    htap("Esc"); yield 0.3
    check("Esc closes the picker only", p.tools.popup == "" and p.snap.phase == "edit")

    # Upscaling: offered when binary present, U -> 2x, Shift+U -> 4x (on small cut)
    check("upscaling offered when upscaler present", REAL_UPSCALE and p.tools.upAvailable)
    clear()
    htap("r"); yield 0.1; drag((100, 100), (200, 200)); yield 0.25
    w_pre = b.picW
    htap("u"); yield 0.7
    check("U upscales 2x and scales marks", b.picW == 2 * w_pre and abs(b.doc.items[0].p0[0] - 200) < 2, b.picW, b.doc.items[0].p0)

    # Remember style between pictures and in shot.json
    b.setTool("arrow"); b.setColour(3); b.setSize(2); b.setStyle("marker")
    b.cancel(); yield 0.45
    yield from open_(); yield 0.5
    check("a new picture opens with no tool", b.tool == "select", b.tool)
    htap("a"); yield 0.15
    check("colour, size and style remembered", (b.colour, b.size, b.style) == (3, 2, "marker"), b.colour, b.size, b.style)
    check("style kept in prefs shot.json", prefs.get("arrow_style", ("marker",), "") == "marker")
    before = files()
    htap("Esc"); yield 0.4
    check("Esc closes without saving", p.snap.phase == "idle" and files() == before, p.snap.phase)


# -- 3b. The same with the mouse, and what else the old bar did --------------------------------------------

def buttons():
    b = p.board
    yield from open_("R1", (500, 300, 900, 600))
    yield 0.7
    park()

    b.setFill(False)
    htap("r"); yield 0.3
    click_item("colour-3"); yield 0.2
    check("click on a swatch sets the colour", b.colour == 3, b.colour)
    click_item("size-2"); yield 0.2
    check("click on a size sets the size", b.size == 2, b.size)
    click_item("filled"); yield 0.2
    check("click on the fill button fills", b.fill is True, b.fill)
    click_item("filled"); yield 0.2
    check("click on the fill button again empties", b.fill is False, b.fill)
    htap("a"); yield 0.35
    styles = [x["id"] for x in p.tools.styles()]
    click_item("style-" + styles[3]); yield 0.3
    check("click on a style preview picks it", b.style == styles[3], b.style)
    drag((150, 150), (450, 350)); yield 0.4
    click_item("colour-2"); yield 0.3
    check("a swatch recolours the selected mark", tuple(b.doc.items[0].color[:3]) == tuple(int(PALETTE[2].lstrip("#")[n:n + 2], 16) / 255 for n in (0, 2, 4)),
          b.doc.items[0].color)

    click_item("undo"); yield 0.3
    click_item("undo"); yield 0.3
    check("Undo button undoes", not b.doc.items, len(b.doc.items))
    click_item("redo"); yield 0.3
    check("Redo button redoes", len(b.doc.items) == 1, len(b.doc.items))
    htap("v"); yield 0.2
    mid = b.doc.items[0].curve.at(0.5)
    pointer.send(at(*mid), "b"); yield 0.3
    click_item("delete"); yield 0.3
    check("Delete button removes the selected mark", not b.doc.items, len(b.doc.items))

    # More with one of its tools in the hand: the button puts it down
    htap("l"); yield 0.3
    click_item("tool-more"); yield 0.3
    check("More button puts down the tool it stands for", b.tool == "select" and p.tools.popup == "", b.tool, p.tools.popup)
    click_item("tool-more"); yield 0.4
    htap("r"); yield 0.3
    check("any other key closes More and does what it always does", p.tools.popup == "" and b.tool == "rect", p.tools.popup, b.tool)

    # Zoom button: back to fit
    htap("v"); pointer.send(at(450, 300), "w -1"); yield 0.5
    z = b.zoom
    check("the size of the picture is told on the zoom button", "900 × 600 px" in b.info, b.info)
    click_item("zoom"); yield 0.6
    check("click on the zoom button fits", z != 100 and b.zoom == 100, z, b.zoom)

    # Cursor shapes as in the old editor
    shape = QtCore.Qt.CursorShape
    htap("r"); yield 0.2
    pointer.send(at(450, 300)); yield 0.2
    check("cursor: cross with a drawing tool", b.cursor == shape.CrossCursor.value, b.cursor)
    htap("v"); yield 0.2
    pointer.send(at(451, 301)); yield 0.2
    check("cursor: arrow with no tool over nothing", b.cursor == shape.ArrowCursor.value, b.cursor)
    hhold("Space", True); yield 0.15
    check("cursor: open hand while Space is held", b.cursor == shape.OpenHandCursor.value, b.cursor)
    hhold("Space", False); yield 0.2

    # Save button tooltip says where it goes; a second key press while editing is ignored
    check("the destination is known for the Save tooltip", p.tools.destination.startswith(os.environ["RIG_SHOTS"]), p.tools.destination)
    turn = p.snap.turn
    p.snap.trigger("region", "while-editing"); yield 0.3
    check("the key again while editing changes nothing", p.snap.phase == "edit" and p.snap.turn == turn, p.snap.phase)

    # Upscale buttons
    clear()
    w = b.picW
    click_item("up2"); yield 1.0
    check("2x button upscales", b.picW == 2 * w, w, b.picW)
    check("the upscaled factor is told", "2× upscaled" in b.info, b.info)
    htap("Esc"); yield 0.5
    yield from open_("R1", (500, 300, 200, 150)); yield 0.6
    w = b.picW
    htap("u", "Shift"); yield 1.0
    check("Shift+U upscales 4x", b.picW == 4 * w, w, b.picW)
    htap("Esc"); yield 0.5
    yield from open_("R1", (500, 300, 200, 150)); yield 0.6
    w = b.picW
    click_item("up4"); yield 1.0
    check("4x button upscales", b.picW == 4 * w, w, b.picW)
    htap("Esc"); yield 0.5

    # Emoji with the mouse, and sized by the size buttons
    yield from open_("R1"); yield 0.6; park()
    b.setSize(1)
    click_item("tool-emoji"); yield 0.6
    check("emoji button opens the picker", p.tools.popup == "emoji", p.tools.popup)
    click_item("group-3"); yield 0.5
    groups = [g["name"] for g in p.tools.emoji_.groupList]
    check("click on a group shows it", p.tools.emoji_.groupName == groups[3], p.tools.emoji_.groupName)
    x, y, _w, _h = rect_of("emojiGrid")
    pointer.send(f"m {x + 23:.1f} {y + 23:.1f}", "b"); yield 0.7
    check("click on an emoji places it in the middle, picker closed",
          len(b.doc.items) == 1 and p.tools.popup == "" and abs(b.doc.items[0].x - b.picW / 2) < 1, len(b.doc.items), p.tools.popup)
    first = b.doc.items[0].size if b.doc.items else 0
    yield 1.5                                     # the sharpening, if any
    clear(); b.setSize(3); click_item("tool-emoji"); yield 0.6
    x, y, _w, _h = rect_of("emojiGrid")
    pointer.send(f"m {x + 23:.1f} {y + 23:.1f}", "b"); yield 0.7
    check("the size in hand sizes the emoji", bool(b.doc.items) and b.doc.items[0].size > first, first, b.doc.items and b.doc.items[0].size)
    b.setSize(1)

    # Close and Save buttons
    have = files()
    click_item("close"); yield 0.6
    check("Close button closes without saving", p.snap.phase == "idle" and files() == have, p.snap.phase)
    yield from open_("R1"); yield 0.6
    click_item("save"); yield 1.6
    check("Save button saves one file", p.snap.phase == "idle" and len(files()) == len(have) + 1, p.snap.phase, len(files()) - len(have))
    saved = max(set(files()) - set(have), default=None)
    check("the file is readable by all (0644), no temporary left", saved is not None and os.stat(saved).st_mode & 0o777 == 0o644
          and not list(Path(saved).parent.glob(".*.tmp")), saved)

    # The monitors are built anew (one comes or goes): the next key works
    p.snap._screens(); yield 1.0
    yield from open_("R1"); yield 0.6
    check("after the monitors are rebuilt the next screenshot opens", p.snap.phase == "edit", p.snap.phase)
    htap("Esc"); yield 0.5


# -- 3c. What the selection shows --------------------------------------------------------------------------

def shown_while_choosing():
    def walk(item):
        yield item
        for child in item.childItems():
            yield from walk(child)

    def texts(stage):
        out = []
        for item in walk(stage.win.contentItem()):
            text = item.property("text")
            if isinstance(text, str) and text and item.isVisible() and item.property("opacity") > 0:
                out.append(text)
        return out

    stage = next(s for s in p.snap.stages if s.name == "R1")
    pointer.send("m 600 400"); yield 0.3            # parked first: the hint is for somebody who does nothing
    serial[0] += 1
    p.snap.trigger("region", f"s{serial[0]}")
    yield 0.6
    yield 1.5
    said = texts(stage)
    check("the hint names Drag, Click, Space, C, Enter, Esc", all(k in said for k in ("Drag", "Click", "Space", "C", "Enter", "Esc")), said)
    pointer.send("m 603 402"); yield 0.5
    side = p.choose.side(stage.index)
    said = texts(stage)
    check("the loupe names the pixel and its colour", any(str(side.ix) in t for t in said) and any(side.colour in t.lower() for t in said), said)
    pointer.send("m 300 300", "d", "m 500 420"); yield 0.5
    said = texts(stage)
    want = f"{side.bw} × {side.bh}"
    check("the size in pixels is shown while dragging", any(want in t for t in said), want, said)
    check("the hint is gone while dragging", "Click" not in said, said)
    pointer.send("u"); yield 0.6
    htap("Esc"); yield 0.5


# -- 4. German (`de`) via Hand AND US (`us`) via wtype keyboard layout checks -------------------------------

def keyboard_layouts():
    b = p.board

    # German `de` layout (real scancodes via Hand)
    set_layout("de")
    yield from open_("R1"); yield 0.6; park()
    clear(); b.setFill(False); b.setTool("rect"); drag((200, 150), (450, 320)); yield 0.25
    htap("f"); yield 0.1
    htap("z", "Ctrl"); yield 0.2
    check("de: Ctrl+Z undoes", not b.doc.items[0].fill)
    htap("z", "Ctrl", "Shift"); yield 0.2
    check("de: Ctrl+Shift+Z redoes", b.doc.items[0].fill)
    htap("z", "Ctrl"); htap("y", "Ctrl"); yield 0.2
    check("de: Ctrl+Y redoes", b.doc.items[0].fill)

    b.setSize(1); yield 0.1
    htap("9", "AltGr"); yield 0.15
    up_de = b.size
    htap("8", "AltGr"); yield 0.15
    check("de: AltGr+8 ([) and AltGr+9 (]) change size", up_de == 2 and b.size == 1, up_de, b.size)

    z0 = b.zoom
    htap("+"); yield 0.15; z_plus = b.zoom
    htap("-"); yield 0.15; z_minus = b.zoom
    htap("0", "Shift"); yield 0.15; z_eq = b.zoom
    htap("0"); yield 0.4
    check("de: +, -, Shift+0 (=) zoom and 0 fits", z_plus > z0 and z_minus < z_plus and z_eq > z_minus and b.zoom == z0,
          z0, z_plus, z_minus, z_eq, b.zoom)

    htap("NumLock")
    htap("KP_Plus"); yield 0.15; z_kp_p = b.zoom
    htap("KP_Minus"); yield 0.15; z_kp_m = b.zoom
    htap("KP_Plus"); yield 0.15; htap("KP_0"); yield 0.4
    htap("NumLock")
    check("de: keypad +, -, 0 zoom and fit", z_kp_p > z0 and z_kp_m < z_kp_p and b.zoom == z0, z_kp_p, z_kp_m, b.zoom)

    htap("1"); yield 0.1
    c1 = b.colour
    htap("3", "Shift"); yield 0.1
    check("de: 1 sets colour 0, Shift+3 (§) leaves colour unchanged", c1 == 0 and b.colour == 0, c1, b.colour)
    htap("Esc"); yield 0.4

    # US `us` layout (via wtype)
    set_layout("us")
    yield from open_("R1"); yield 0.6; park()
    clear(); b.setFill(False); b.setTool("rect"); drag((200, 150), (450, 320)); yield 0.25
    wtype("f"); yield 0.1
    key("z", "ctrl"); yield 0.2
    check("us: Ctrl+Z undoes", not b.doc.items[0].fill)
    key("z", "ctrl", "shift"); yield 0.2
    check("us: Ctrl+Shift+Z redoes", b.doc.items[0].fill)
    key("z", "ctrl"); key("y", "ctrl"); yield 0.2
    check("us: Ctrl+Y redoes", b.doc.items[0].fill)

    b.setSize(1); yield 0.1
    wtype("]"); yield 0.15; up_us = b.size
    wtype("["); yield 0.15
    check("us: [ and ] change size", up_us == 2 and b.size == 1, up_us, b.size)

    z0 = b.zoom
    wtype("+"); yield 0.15; zp = b.zoom
    key("minus"); yield 0.15; zm = b.zoom
    wtype("="); yield 0.15; ze = b.zoom
    wtype("0"); yield 0.4
    check("us: +, -, = zoom and 0 fits", zp > z0 and zm < zp and ze > zm and b.zoom == z0, z0, zp, zm, ze, b.zoom)
    htap("Esc"); yield 0.4


# -- 5. Saving, delivery, pixel baking, fallback, corner preview (R1 & R2) -----------------------------------

def saving():
    for mon, box in (("R1", (500, 300, 900, 600)), ("R2", (400, 200, 700, 500))):
        yield from open_(mon, box); yield 0.6
        htap("d"); drag((100, 100), (300, 200)); yield 0.3
        colour = p.board.doc.items[0].color if p.board.doc.items else None
        # Add blur overlapping part of the picture to verify blur & redact both bake
        htap("b"); drag((400, 100), (500, 200)); yield 0.3
        have = files()
        hhold("Return", True); yield 0.08
        check(f"{mon}: Enter held down does not save yet", p.snap.phase == "edit", p.snap.phase)
        hhold("Return", False); yield 1.5
        new = [f for f in files() if f not in have]
        check(f"{mon}: Enter saves one file on release", len(new) == 1 and p.snap.phase == "idle", new)
        if not new:
            continue
        name = os.path.basename(new[0])
        check(f"{mon}: name is <month>/dd-mm-yyyy--HH-MM-SS.png",
              re.fullmatch(r"\d\d-\d\d-\d{4}--\d\d-\d\d-\d\d(-\d+)?\.png", name)
              and re.fullmatch(r"\d{4}-\d\d", os.path.basename(os.path.dirname(new[0]))), new[0])
        im = Image.open(new[0]).convert("RGB")
        want = tuple(round(c * 255) for c in colour[:3]) if colour else None
        check(f"{mon}: file has cut size and baked mark", im.size == box[2:] and im.getpixel((200, 150)) == want,
              im.size, im.getpixel((200, 150)), want)
        types = subprocess.run(["wl-paste", "-l"], capture_output=True, text=True, timeout=5).stdout.split()
        data = subprocess.run(["wl-paste", "-t", "image/png"], capture_output=True, timeout=5).stdout
        check(f"{mon}: clipboard holds same PNG", "image/png" in types and data == open(new[0], "rb").read(), types)
        check(f"{mon}: MAGPIE_QUIET flag touched", os.path.exists(os.environ["MAGPIE_QUIET"]))
        from magpie.config import load
        from magpie.store import Store
        s = Store(load().store)
        found = s.search("", source="screenshot")
        s.db.close()
        check(f"{mon}: entry indexed in magpie store", len(found) >= 1, len(found))

    calls = os.environ["RIG_CALLS"]
    said = open(calls).read() if os.path.exists(calls) else ""
    check("no notify-send after normal save (corner preview instead)", "notify-send" not in said, said)
    check("shutter sound played", "pw-play" in said or "paplay" in said or p.finish.player is None, said[-200:])
    check("preview card is up", p.finish.card is not None and p.finish.card.up)
    if p.finish.card is not None and p.finish.card.up:
        sent = []
        p.finish.curl = lambda cmd, **k: (sent.append(cmd), subprocess.CompletedProcess(cmd, 0, "https://example.invalid/x.png", ""))[1]
        p.finish.upload(); yield 0.8
        clip = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, errors="replace", timeout=5).stdout
        check("upload from card copies link", sent and clip == "https://example.invalid/x.png", clip)
        p.finish.click(); yield 0.6
        check("click on card opens file (xdg-open)", "xdg-open" in open(calls).read())

    # Fallback when shots_root is unmounted: bar warns, saves to fallback, notify-send fires
    cfg_path = Path(os.environ["MAGPIE_CONFIG"])
    orig_cfg = cfg_path.read_text()
    fb_dir = Path(os.environ["RIG_SHOTS"]) / "fallback"
    try:
        cfg_path.write_text(orig_cfg.replace(f'shots_root = "{os.environ["RIG_SHOTS"]}"', 'shots_root = "/nonexistent-mount-parity/shots"')
                            .replace(f'shots_fallback = "{os.environ["RIG_SHOTS"]}"', f'shots_fallback = "{fb_dir}"'))
        yield from open_("R1", (300, 300, 400, 300)); yield 0.5
        check("fallback: bar warns Drive missing", p.tools.missing and find("missing").isVisible(), p.tools.missing)
        if os.path.exists(calls):
            os.remove(calls)
        htap("Return"); yield 1.3
        fb_files = list(fb_dir.rglob("*.png"))
        fb_said = open(calls).read() if os.path.exists(calls) else ""
        check("fallback: saved to fallback and notify-send called", len(fb_files) == 1 and "notify-send" in fb_said and "Drive is not mounted" in fb_said,
              fb_files, fb_said[-200:])
    finally:
        cfg_path.write_text(orig_cfg)


def saving_first():
    for f in files():
        os.remove(f)
    if os.path.exists(os.environ["RIG_CALLS"]):
        os.remove(os.environ["RIG_CALLS"])
    set_layout("de")
    yield 0.1


def script():
    yield 1.4
    for part in (saving_first, modes, choosing, editing, buttons, shown_while_choosing, keyboard_layouts, saving):
        try:
            yield from part()
        except Exception as error:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            check(f"{part.__name__} ran to its end", False, error)
            if p.snap.phase != "idle":
                p.snap.cancel()
            yield 0.5
    set_layout("us")
    hand.stop()
    if pointer.p.poll() is None:
        pointer.p.terminate()
    print(f"TOTAL {total[0]} PASS {total[0] - len(bad)} FAIL {len(bad)}", flush=True)


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        sys.stdout.flush()
        os._exit(bool(bad))


def broken(*what):
    sys.__excepthook__(*what)
    sys.stderr.flush()


clock.timeout.connect(step)
sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
