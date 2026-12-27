"""The owner's everyday tasks with real keys and a real pointer at a human pace: what is expected of each step, PASS or FAIL, and the
pictures (user-*.png in $RIG_OUT) for looking at.

    tests/rig/shot/run.sh user_check.py [basic marks crop esc twice all_mon preview_check]

Run one or two parts at a time; no part may take longer than 90 s.
"""
import json
import os
import subprocess
import sys
import time

import numpy as np
from PIL import Image

from drive import Beat, Under, grim, keep, new_shot, press, preview, shots, tool_surfaces, wait
from magpie.snap.finish import layout
from pointer import Pointer
from stopwatch import Hand

OUT = os.environ["RIG_OUT"]
u = Under("new").start().bind()
h = Hand()
wheel = Pointer()
pos = [(600, 500)]
results = []


def check(name, ok, *more):
    results.append((name, bool(ok), " ".join(str(m) for m in more)))
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    return bool(ok)


def off(x, y, box=None) -> int:
    """How many pixels differ by more than 2 in any channel; -1 if the sizes differ."""
    if box:
        x, y = x.crop(box), y.crop(box)
    if x.size != y.size:
        return -1
    return int((np.abs(np.asarray(x, np.int16) - np.asarray(y, np.int16)).max(axis=2) > 2).sum())


def move(p, ms=250):
    h.do(*Hand.path(pos[0], p, ms, 8, True))
    pos[0] = p


def drag(a, b, ms=300):
    move(a)
    h.do("s 120", "d", *Hand.path(a, b, ms, 8, True), "s 120", "u", "s 200")
    pos[0] = b


def click(p):
    move(p)
    h.do("s 100", "d", "s 60", "u", "s 150")


def key(*names, after=0.25):
    for n in names:
        h.do(*(Hand.chord(n) if "+" in n else [Hand.tap(n)]), "s 80")
    time.sleep(after)


def pic(name, out="R1"):
    time.sleep(0.35)
    return grim(f"{OUT}/user-{name}.png", out)


def nat(a, b, s=1.25, ox=0):
    return (round((min(a[0], b[0]) - ox) * s), round(min(a[1], b[1]) * s), round((max(a[0], b[0]) - ox) * s), round(max(a[1], b[1]) * s))


def start(mode="region"):
    press(h, mode)
    time.sleep(0.45)


def enter(name, want=None):
    """Enter; the saved picture, checked against `want` if there is one."""
    before = shots()
    key("Return", after=0.05)
    f = new_shot(before, 4)
    if not f:
        check(f"{name}: Enter saves", False, tool_surfaces())
        u.close(h)
        return None
    im = Image.open(f).convert("RGB")
    im.save(f"{OUT}/user-{name}-saved.png")
    if want is None:
        check(f"{name}: Enter saves", True, f"{im.size[0]}x{im.size[1]}")
    else:
        n = off(want, im)
        check(f"{name}: the file is what was on the screen", n == 0, f"{im.size} against {want.size}, {n} pixels differ")
    time.sleep(0.5)
    return im


def basic():
    boxes = [((300, 200), (900, 600)), ((0, 0), (200, 140)), ((1800, 1000), (2047, 1151)), ((500, 300), (512, 309)), ((900, 700), (400, 100)),
             ((0, 500), (2047, 640)), ((60, 60), (1500, 900)), ((700, 300), (703, 303)), ((2048 + 300, 200), (2048 + 800, 500)), ((2048 + 1700, 900), (2048 + 1919, 1079))]
    for i, (a, b) in enumerate(boxes):
        right = a[0] >= 2048
        mon, s, ox = ("R2", 1, 2048) if right else ("R1", 1.25, 0)
        if max(a[0], b[0]) > (3600 if right else 1700):
            wait(lambda: not preview(), 7)
        move(a)
        time.sleep(0.6)
        clean = grim(f"{OUT}/user-clean.png", mon)
        start()
        drag(a, b)
        if i in (0, 1, 2, 3, 7):
            pic(f"basic{i}", mon)
        if i == 7:                                        # 3 x 3 logical is smaller than a drag: nothing is chosen, or the window under it
            u.close(h)
            continue
        enter(f"basic{i} {a}-{b}", clean.crop(nat(a, b, s, ox)))
        if i in (0, 2):
            pic(f"basic{i}-preview", mon)
            check(f"basic{i}: the preview is up after saving", preview(), preview())
        u.close(h)


def windows():
    cl = json.loads(subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True).stdout)
    return [c for c in cl if c["at"][0] < 2048]


def marks():
    own = None
    if not windows():                                     # the invented windows open on whichever monitor the last run left the pointer
        move((700, 500))
        own = Beat("--ears")
        time.sleep(0.5)
    c = windows()[0]
    x, y, w, ht = *c["at"], *c["size"]
    box = nat((x, y), (x + w, y + ht))
    inner = (box[0] + 10, box[1] + 10, box[2] - 10, box[3] - 90)          # away from the bar, which may lie over the lower edge
    move((20, 1100))
    clean = pic("win-clean")
    start()
    move((x + 120, y + 120))                              # the loupe and the size stay clear of most of the window
    hover = pic("win-hover")
    aside = (box[2] + 200, 300, box[2] + 260, 360) if box[2] < 2200 else (box[0] - 260, 300, box[0] - 200, 360)      # not in that window
    check("the window under the pointer is the bright one", off(hover, clean, (inner[0] + 400, inner[1] + 400, inner[2], inner[3])) < 100 and off(hover, clean, aside) > 3000,
          off(hover, clean, (inner[0] + 400, inner[1] + 400, inner[2], inner[3])))
    click((x + 120, y + 120))
    chosen = pic("win-chosen")
    check("a click takes that window", tool_surfaces() and off(chosen, clean, inner) < 600, off(chosen, clean, inner))
    key("a")
    drag((x + w - 100, y + ht - 60), (x + 300, y + 100))
    top = (inner[0], inner[1], inner[2], inner[3] - 200)      # without the strip, which comes and goes with the selection
    want = pic("win-arrow")
    check("an arrow is drawn", off(want, chosen, inner) > 500, off(want, chosen, inner))
    key("3")
    red = pic("win-arrow-recoloured")
    check("3 recolours the selected arrow", off(red, want, inner) > 500, off(red, want, inner))
    key("v")
    tip, tail = (x + 300, y + 100), (x + w - 100, y + ht - 60)
    on = (tip[0] + (tail[0] - tip[0]) / 4, tip[1] + (tail[1] - tip[1]) / 4)     # on the arrow, clear of its handles
    drag(on, (on[0] + 50, on[1] + 30))
    moved = pic("win-arrow-moved")
    drag((x + 350, y + 130), (x + 420, y + 180))
    resized = pic("win-arrow-resized")
    check("the arrow moves and is reshaped", off(moved, red, inner) > 500 and off(resized, moved, inner) > 100, off(moved, red, inner),
          off(resized, moved, inner))
    key("Delete")
    gone = pic("win-arrow-deleted")
    check("Delete removes it", off(gone, chosen, inner) < 2000, off(gone, chosen, inner))
    key("Ctrl+z", "Ctrl+z", "Ctrl+z")
    undone = pic("win-undone")
    check("three undos are back before the move", off(undone, red, top) < 3000, off(undone, red, top))
    key("Ctrl+Shift+z", "Ctrl+Shift+z")
    redone = pic("win-redone")
    check("two redos are the reshaped arrow", off(redone, resized, top) < 3000, off(redone, resized, top))
    move((20, 1100))
    saved = enter("window-arrow")
    if saved is not None:
        view = pic("win-after")                           # the desktop again; the file is compared with the last editor picture
        last = redone.crop(box)
        check("window-arrow: size and inner pixels as on the screen", saved.size == last.size
              and off(saved, last, (10, 10, last.width - 10, last.height - 90)) < 1500, saved.size, last.size)
        del view
    u.close(h)

    # blur, box, word
    a, b = (200, 150), (1100, 700)
    start()
    drag(a, b)
    bare = pic("blur-bare")
    key("b")
    drag((230, 200), (480, 240))
    key("r")
    drag((250, 300), (800, 340))
    boxed = pic("blur-box")
    check("blur changes what it covers", off(boxed, bare, nat((240, 205), (470, 235))) > 200, off(boxed, bare, nat((240, 205), (470, 235))))
    check("a box is drawn", off(boxed, bare, nat((245, 295), (805, 345))) > 500)
    key("t")
    click((600, 500))
    h.do(Hand.tap("h"), Hand.tap("i"))
    key("Return")
    mid = pic("text-mid")
    check("a word is typed", off(mid, boxed, nat((595, 490), (700, 540))) > 50, off(mid, boxed, nat((595, 490), (700, 540))))
    check("Enter in the text does not save", tool_surfaces())
    click((1070, 600))
    for ch in "thisisaverylongpieceoftextwhichdoesnotfitatall":
        h.do(Hand.tap(ch), "s 15")
    pic("text-edge-typing")
    key("Return")
    key("v")
    click((180 + 900, 480))                              # nothing there: nothing stays selected, no handles in the picture
    move((20, 1100))
    edge = pic("text-edge")
    enter("blur-box-text", edge.crop(nat(a, b)))
    u.close(h)

    # under the bar, out and back; emoji
    a, b = (500, 200), (1200, 600)
    start()
    drag(a, b)
    below = pic("bar-below")
    key("a")
    move((700, 500))
    h.do("s 100", "d", *Hand.path((700, 500), (760, 630), 300, 8), "s 300")
    pos[0] = (760, 630)
    under = pic("draw-under-bar")
    h.do(*Hand.path((760, 630), (900, 400), 300, 8), "u")
    pos[0] = (900, 400)
    drawn = pic("draw-back")
    bar = nat((700, 610), (1000, 660))
    check("the bar steps aside while drawing under it", off(under, below, bar) > 500, off(under, below, bar))
    check("the arrow stays", off(drawn, below, nat((690, 390), (910, 510))) > 500)
    click((830, 515))
    key("v")
    click((830, 515))
    pic("arrow-selected")
    key("Delete")
    deleted = pic("arrow-deleted")
    check("click and Delete removes the arrow", off(deleted, below, nat((690, 390), (910, 510))) < 300, off(deleted, below, nat((690, 390), (910, 510))))
    key("e")
    for ch in "fire":
        h.do(Hand.tap(ch), "s 60")
    opened = pic("emoji-open")
    check("E opens the picker", off(opened, deleted) > 20000, off(opened, deleted))
    key("Return")
    picked = pic("emoji-picked")
    mid_box = nat((820, 370), (880, 430))
    check("Enter places the emoji in the middle of the cut-out", off(picked, deleted, mid_box) > 500, off(picked, deleted, mid_box))
    drag((850, 400), (700, 350))
    moved = pic("emoji-moved")
    check("the emoji can be moved", off(moved, picked, mid_box) > 500, off(moved, picked, mid_box))
    drag((738, 388), (780, 430))
    pic("emoji-resized")
    click((550, 250))
    move((20, 1100))
    time.sleep(0.8)
    placed = pic("emoji-placed")
    check("the emoji stays on the picture", off(placed, deleted, nat(a, b)) > 500)
    enter("emoji", pic("emoji-before").crop(nat(a, b)))
    u.close(h)

    # zoom, draw, zoom out
    start()
    drag(a, b)
    bare = pic("zoom-bare")
    move((800, 400))
    wheel.send("m 800 400", "w -1", "s 150", "w -1", "s 150", "w -1", "s 300")
    wheel.wait(7)
    zoomed = pic("zoomed")
    check("the wheel zooms", off(zoomed, bare, nat(a, b)) > 3000, off(zoomed, bare, nat(a, b)))
    key("d")
    drag((760, 380), (880, 420))
    black = pic("zoom-drawn")
    check("a bar is drawn while zoomed", off(black, zoomed, nat((765, 385), (875, 415))) > 1000)
    key("0", after=0.6)
    click((550, 250))
    move((20, 1100))
    enter("zoom", pic("zoom-out").crop(nat(a, b)))
    u.close(h)

    # whole monitor, arrow near the lower edge
    start("monitor")
    full = pic("full")
    key("a")
    drag((700, 1140), (1100, 1070))
    pic("full-arrow-on-bar")
    drag((600, 1020), (900, 1120))
    move((20, 20))
    last = pic("full-arrow")
    check("two arrows are drawn near the lower edge", off(last, full, nat((590, 1000), (1110, 1150))) > 1000)
    saved = enter("full")
    if saved is not None:
        check("full: the file has the whole monitor", saved.size == full.size, saved.size)
        check("full: the part above the bar is what was on the screen", off(saved, last, (100, 100, 2400, 1150)) == 0,
              off(saved, last, (100, 100, 2400, 1150)))
    u.close(h)
    if own:
        own.stop()


def crop():
    a, b = (500, 250), (1100, 600)
    move((20, 1100))
    clean = pic("crop-clean")

    def at_edges(name, image, x0, x1, y=400):
        """Bright inside the cut-out, dimmed just outside, along a line through it (logical x0..x1)."""
        ys = round(y * 1.25)
        lit = lambda x: off(image, clean, (round(x * 1.25), ys, round(x * 1.25) + 4, ys + 4)) == 0
        inside = lit(x0 + 6) and lit(x1 - 8)
        outside = (x0 < 10 or not lit(x0 - 10)) and (x1 > 2030 or not lit(x1 + 8))
        check(f"crop {name}: the cut-out is {x0}..{x1}", inside and outside, f"inside lit {inside}, outside dimmed {outside}")

    start()
    drag(a, b)
    at_edges("dragged", pic("crop0"), 500, 1100)
    drag((1100, 425), (1400, 425))
    drag((500, 250), (350, 150))
    at_edges("pulled larger", pic("crop-larger"), 350, 1400)
    drag((1400, 375), (1000, 375))
    at_edges("right edge in", pic("crop-smaller"), 350, 1000)
    drag((350, 375), (1300, 375))
    at_edges("left edge over the right one", pic("crop-over"), 1000, 1300)
    drag((1300, 375), (2047, 375))
    at_edges("to the monitor's edge", pic("crop-to-edge"), 1000, 2047)
    saved = enter("crop")
    if saved is not None:
        check("crop: the file has the pulled size", abs(saved.width - 1309) <= 3 and abs(saved.height - 563) <= 3, saved.size)
    u.close(h)


def esc():
    for name, steps, want in (("choose", [], 1), ("dragging", ["drag-held"], 1), ("edit", ["drag"], 1), ("marks", ["drag", "mark"], 1),
                              ("crop", ["drag", "crop"], 2), ("text", ["drag", "text"], 2)):
        start()
        if "drag-held" in steps:
            move((300, 300))
            h.do("d", *Hand.path((300, 300), (600, 500), 200, 8))
        if "drag" in steps:
            drag((300, 300), (900, 600))
        if "mark" in steps:
            key("a")
            drag((400, 400), (700, 500))
        if "crop" in steps:
            key("c")
            drag((360, 340), (820, 540))
        if "text" in steps:
            key("t")
            click((500, 450))
            h.do(Hand.tap("h"), Hand.tap("i"))
        before = shots()
        n = 0
        while tool_surfaces() and n < 4:
            key("Esc", after=0.4)
            n += 1
        if "drag-held" in steps:
            h.do("u")
        check(f"esc {name}: closed after {want} press(es), nothing saved", n == want and not tool_surfaces() and shots() == before,
              f"{n} presses, {len(shots() - before)} saved")


def twice():
    start()
    drag((300, 200), (900, 600))
    before = shots()
    h.do(Hand.tap("Return"), "s 80")
    press(h, "region")
    time.sleep(0.5)
    check("the key during the flight opens a new selection, the picture is saved", tool_surfaces() and len(shots() - before) == 1,
          tool_surfaces(), len(shots() - before))
    pic("second-during-flight")
    drag((350, 250), (800, 500))
    enter("second")
    check("twice: the preview is up", wait(preview, 2), preview())
    pic("preview-there")
    press(h, "region")
    time.sleep(0.5)
    pic("third-with-preview")
    check("the key with the preview up opens and takes the preview away", tool_surfaces() and not preview(), tool_surfaces(preview=True))
    u.close(h)
    press(h, "region")
    time.sleep(0.15)
    press(h, "region")
    time.sleep(0.5)
    check("the key twice leaves nothing open", not tool_surfaces(), tool_surfaces())


def all_mon():
    move((20, 1100))
    clean = pic("all-clean")
    start("all")
    r1 = pic("all-r1")
    pic("all-r2", "R2")
    check("all monitors opens the editor", tool_surfaces() and off(r1, clean) > 100000, tool_surfaces())
    key("a")
    drag((500, 500), (700, 600))
    drag((1400, 500), (1600, 600))
    marked = pic("all-marked")
    check("arrows are drawn on the composed picture", off(marked, r1) > 1000, off(marked, r1))
    saved = enter("all")
    if saved is not None:
        check("all monitors: the file is both monitors", saved.size == (4960, 1440), saved.size)
    u.close(h)


def calls() -> str:
    path = os.environ["RIG_CALLS"]
    return open(path).read() if os.path.exists(path) else ""


def card_at(size, screen, origin, dpr):
    """The preview card on a monitor: its top left corner in the desktop's layout, and its size."""
    plan = layout(*size, dpr)
    return (origin + screen[0] - plan["ww"] + plan["cx"], screen[1] - plan["wh"] + plan["cy"], plan["cw"], plan["ch"])


def preview_check():
    wait(lambda: not preview(), 7)
    start()
    drag((300, 200), (800, 500))
    enter("preview-r1")
    check("preview: up on R1", any(s.startswith("R1:") for s in preview()), preview())
    pic("preview-r1-shown")
    t = time.monotonic()
    gone = wait(lambda: not preview(), 9)
    check("preview: leaves by itself after about 6 s", gone and 3 < time.monotonic() - t < 8, f"{time.monotonic() - t:.1f} s more")
    start()
    drag((2048 + 300, 200), (2048 + 800, 500))
    saved = enter("preview-r2")
    check("preview: up on R2 for a picture from R2", any(s.startswith("R2:") for s in preview()), preview())
    pic("preview-r2-shown", "R2")
    if saved is not None:
        x, y, w, ht = card_at(saved.size, (1920, 1080), 2048, 1.0)
        said = calls()
        click((x + w / 2, y + ht / 2))
        time.sleep(0.4)
        check("preview: a click opens the file", "xdg-open" in calls()[len(said):], calls()[len(said):].strip())
    wait(lambda: not preview(), 4)
    start()
    drag((300, 200), (800, 500))
    saved = enter("preview-up")
    if saved is not None:
        x, y, w, ht = card_at(saved.size, (2048, 1152), 0, 1.25)
        move((x + w / 2, y + ht / 2))
        time.sleep(0.3)
        pic("preview-hover")
        said = calls()
        click((x + 20, y + 20))
        time.sleep(0.8)
        check("preview: the chip uploads", "curl" in calls()[len(said):], calls()[len(said):].strip()[:150])


PARTS = ["basic", "marks", "crop", "esc", "twice", "all_mon", "preview_check"]
try:
    for what in sys.argv[1:] or PARTS:
        print("==", what, flush=True)
        began = time.monotonic()
        try:
            globals()[what]()
        except Exception as e:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            check(f"{what} runs to its end", False, repr(e))
            u.close(h)
        took = time.monotonic() - began
        check(f"{what} takes no longer than 90 s", took <= 90, f"{took:.0f} s")
finally:
    bad = sum(not ok for _n, ok, _m in results)
    print(u.log.read_text()[-1500:])
    u.stop()
    keep("user", results)
    print(f"TOTAL {len(results)} PASS {len(results) - bad} FAIL {bad}")
sys.exit(1 if bad else 0)
