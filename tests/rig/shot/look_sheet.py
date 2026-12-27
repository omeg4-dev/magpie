"""A picture of every visible state, on both monitors, then one labelled contact sheet per monitor.

    [LOOK=dark|light] tests/rig/shot/run.sh look_sheet.py       single pictures in $RIG_OUT; sheets, crops and the comparison in $RIG_OUT/look
"""
import os
import subprocess
import sys
import time
from pathlib import Path

LOOK = os.environ.get("LOOK", "dark")
OUT = os.environ["RIG_OUT"]
LOOKS = f"{OUT}/look"
os.makedirs(LOOKS, exist_ok=True)
if LOOK == "light":
    where = Path(OUT) / "light-palette"
    where.mkdir(exist_ok=True)
    (where / "noctalia.lua").write_text("".join(f'local {k} = "rgb({v})"\n' for k, v in (
        ("primary", "8a4a5c"), ("surface", "fff8f7"), ("secondary", "6f585c"), ("error", "ba1a1a"), ("tertiary", "7b5830"), ("surface_lowest", "ffffff"))))
    os.environ["MAGPIE_PALETTE"] = str(where)
os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from PySide6 import QtCore  # noqa: E402
from pointer import Pointer  # noqa: E402

program.lean()
p = program.Program()
K = QtCore.Qt.Key
MONITORS = ("R1", "R2")
shots = {m: [] for m in MONITORS}
mon, serial = "R1", 0


def find(name, item=None):
    item = item or p.snap.editor
    if item.objectName() == name:
        return item
    for child in item.childItems():
        got = find(name, child)
        if got is not None:
            return got
    return None


def origin():
    g = next(s for s in p.snap.stages if s.name == mon).win.screen().geometry()
    return g.x(), g.y(), g.width(), g.height()


def hover(name, down=False):
    item = find(name)
    at = item.mapToScene(QtCore.QPointF(item.width() / 2, item.height() / 2))
    x, y, _, _ = origin()
    pointer.send(f"m {x + at.x():.1f} {y + at.y():.1f}", *(["d"] if down else []))


def at(fx, fy, *more):
    x, y, w, h = origin()
    pointer.send(f"m {x + w * fx:.1f} {y + h * fy:.1f}", *more)


def grab(label):
    path = f"{OUT}/sheet-{LOOK}-{mon}-{len(shots[mon]):02d}.png"
    subprocess.run(["grim", "-o", mon, path], check=True)
    shots[mon].append((label, path))


def open_at(box):
    global serial
    serial += 1
    p.snap.trigger("region", f"s{serial}")
    stage = next(s for s in p.snap.stages if s.name == mon)
    p.snap._chosen(stage.index, box or (0, 0, stage.shot.pw, stage.shot.ph))


def choosing():
    global serial
    for label, spot in (("choose: over a window", (0.5, 0.5)), ("choose: corner tl", (0.004, 0.006)),
                        ("choose: corner tr", (0.996, 0.006)), ("choose: corner bl", (0.004, 0.994)),
                        ("choose: corner br", (0.996, 0.994))):
        serial += 1
        p.snap.trigger("region", f"c{serial}")
        yield 0.25
        at(*spot)
        yield 0.5
        grab(label)
        if spot == (0.5, 0.5):
            stage = next(s for s in p.snap.stages if s.name == mon)
            p.snap.key(stage.index, int(K.Key_C), "c", 0, True, False)
            p.snap.key(stage.index, int(K.Key_C), "c", 0, False, False)
            yield 0.25
            grab("choose: colour copied")
            at(0.2, 0.25, "d")
            at(0.55, 0.6)
            yield 0.4
            grab("choose: dragging")
        esc()
        pointer.send("u")
        yield 0.3
    at(0.35, 0.35)                       # there before it opens: a pointer that moves puts the hint off
    yield 0.2
    serial += 1
    p.snap.trigger("region", f"c{serial}")
    yield 2.1
    grab("choose: hint")
    esc()
    yield 0.3


def esc():
    p.snap.key(0, K.Key_Escape, "", 0, True, False)
    p.snap.key(0, K.Key_Escape, "", 0, False, False)


def editing():
    b, t = p.board, p.tools
    stage = next(s for s in p.snap.stages if s.name == mon)
    W, H = (2560, 1440) if mon == "R1" else (1920, 1080)
    open_at((int(W * 0.22), int(H * 0.22), int(W * 0.42), int(H * 0.38)))
    yield 0.7
    b.setColour(0)
    at(0.02, 0.9)
    yield 0.2
    grab("edit: fresh")
    for tool in ("arrow", "ellipse", "rect", "pen", "text", "blur", "crop", "line", "highlighter", "badge", "pixelate", "redact"):
        b.setTool(tool)
        yield 0.35
        if tool == "crop":
            at(0.28, 0.28, "d")
            at(0.45, 0.42)
            at(0.56, 0.50, "u")
            yield 0.35
            at(0.02, 0.9)
            yield 0.15
        grab("tool " + tool)
    b.setTool("select")
    b.setTool("arrow")
    b.setColour(7)
    yield 0.25
    grab("style white")
    b.setColour(8)
    yield 0.25
    grab("style black")
    b.setColour(0)
    yield 0.2
    at(0.3, 0.3, "d")
    at(0.4, 0.4)
    at(0.5, 0.45, "u")
    yield 0.4
    at(0.02, 0.9)
    yield 0.3
    grab("arrow drawn")
    for name in ("tool-arrow", "tool-rect", "save", "close"):
        hover(name)
        yield 0.75
        grab("hover+tip " + name)
    hover("tool-pen", down=True)
    yield 0.3
    grab("pressed pen")
    at(0.02, 0.9, "u")
    hover("redo")
    yield 0.75
    grab("disabled redo hovered")
    at(0.02, 0.9)
    t.openMore()
    yield 0.4
    hover("more-badge")
    yield 0.3
    grab("More")
    t.closePopup()
    b.setTool("select")
    b._select(b.doc.items[0])
    b._dirty()
    yield 0.4
    grab("selected mark")
    b.setTool("text")
    at(0.35, 0.35, "b")
    yield 0.2
    subprocess.run(["wtype", "typing some text"])
    yield 0.4
    grab("text being typed")
    b.finishText()
    b.setTool("select")
    at(0.02, 0.9)
    yield 0.2
    t.openEmoji()
    yield 1.0
    grab("emoji recent")
    hover("group-1")
    pointer.send("b")
    at(0.02, 0.9)
    yield 0.8
    grab("emoji category")
    eg = find("emojiGrid")
    ep = eg.mapToScene(QtCore.QPointF(23 * 3 + 23, 23))
    ox, oy, _, _ = origin()
    pointer.send(f"m {ox + ep.x():.1f} {oy + ep.y():.1f}")
    yield 0.7
    grab("emoji tooltip")
    at(0.02, 0.9)
    find("emojiSearch").setProperty("text", "fire")
    yield 0.8
    grab("emoji search")
    find("emojiSearch").setProperty("text", "qqqqzz")
    yield 0.6
    grab("emoji no result")
    t.closePopup()
    at(0.02, 0.9)
    b.wheel(W * 0.2, H * 0.2, 0, 360, 0, 0, 0)
    yield 0.6
    grab("zoomed")
    b.fit()
    yield 0.3
    t._upscale_state("busy", 45)
    yield 0.4
    grab("upscaling")
    t._upscale_state("error", error="Upscale failed: out of graphics memory")
    t._on_where(t._turn, True, "/tmp")
    yield 0.5
    grab("failed + drive missing")
    b.cancel()
    yield 0.4
    extra = [("bar inside (whole monitor)", None), ("tiny 12x12", (W // 2, H // 2, 12, 12)), ("tall narrow", (W // 3, H // 12, 60, H * 3 // 4)),
             ("bar above (bottom right)", (W - 300, H - 200, 300, 200))]
    if mon == "R2":
        extra += [("bg light", (1020, 40, 760, 220)), ("bg dark", (80, 40, 760, 220)), ("bg busy", (990, 200, 820, 170))]
    for label, box in extra:
        open_at(box)
        yield 0.7
        if label.startswith("bg ") or label.startswith("bar "):
            b.setTool("arrow")
            yield 0.25
        at(0.02, 0.9)
        yield 0.2
        grab(label)
        b.cancel()
        yield 0.35


def card():
    open_at((200, 200, 800, 500))
    yield 0.5
    p.board.save()
    yield 1.2
    win = p.finish.card.win if hasattr(p, "finish") else p.snap.finish.card.win
    at(0.5, 0.5)
    yield 0.2
    grab("card")
    x, y, w, h = origin()
    cx, cy = win.property("card_cx"), win.property("card_cy")
    pointer.send(f"m {x + w - win.width() + cx + 40:.0f} {y + h - win.height() + cy + 50:.0f}")
    yield 0.5
    grab("card hover")
    for status in ("Uploading…", "Link copied", "Upload failed"):
        win.setProperty("status", status)
        yield 0.25
        grab("card " + status)
    win.setProperty("status", "")
    (p.finish if hasattr(p, "finish") else p.snap.finish).hide_now()
    at(0.5, 0.5)
    yield 0.3


def crop4x(path, box):
    x, y, w, h = box
    im = Image.open(path).convert("RGB").crop((x, y, x + w, y + h))
    return im.resize((im.width * 4, im.height * 4), Image.Resampling.NEAREST)


def sheets():
    for m, got in shots.items():
        cols, cw = 4, 640
        first = Image.open(got[0][1])
        ch = round(first.height * cw / first.width)
        sheet = Image.new("RGB", (cols * cw, -(-len(got) // cols) * (ch + 22)), "#ff00ff")
        draw = ImageDraw.Draw(sheet)
        for n, (label, path) in enumerate(got):
            x, y = n % cols * cw, n // cols * (ch + 22)
            sheet.paste(Image.open(path).convert("RGB").resize((cw, ch), Image.LANCZOS), (x, y + 22))
            draw.text((x + 6, y + 5), f"{n:02d} {label}", fill="white")
        sheet.save(f"{LOOKS}/sheet-{LOOK}-{m}.png")
        print("PASS sheet", f"{LOOKS}/sheet-{LOOK}-{m}.png", len(got), flush=True)

        # Enlarged 4x nearest-neighbour crops of icons, text, corners, 1px lines
        by = {label: path for label, path in got}
        W, H = first.size
        cx, cy = W // 2, H // 2
        picks = []
        if "tool arrow" in by:
            picks.append(("bar + strip (red)", crop4x(by["tool arrow"], (cx - 460, int(H * 0.59), 920, 140))))
        if "style white" in by:
            picks.append(("strip (white)", crop4x(by["style white"], (cx - 340, int(H * 0.635), 680, 68))))
        if "style black" in by:
            picks.append(("strip (black)", crop4x(by["style black"], (cx - 340, int(H * 0.635), 680, 68))))
        if "More" in by:
            picks.append(("More menu", crop4x(by["More"], (cx - 260, int(H * 0.39), 300, 260))))
        if "emoji category" in by:
            picks.append(("Emoji top+bottom", crop4x(by["emoji category"], (cx - 380, int(H * 0.16), 580, 520))))
        if "hover+tip save" in by:
            picks.append(("Tooltip save", crop4x(by["hover+tip save"], (cx + 20, int(H * 0.53), 560, 140))))
        if "choose: over a window" in by:
            picks.append(("Loupe + pill", crop4x(by["choose: over a window"], (cx - 20, cy - 20, 260, 260))))
        if "choose: hint" in by:
            picks.append(("ChooseHint", crop4x(by["choose: hint"], (cx - 420, 18, 840, 90))))
        if "tool crop" in by:
            picks.append(("CropFrame", crop4x(by["tool crop"], (int(W * 0.25), int(H * 0.25), int(W * 0.35), int(H * 0.3)))))
        if "card hover" in by:
            picks.append(("Preview hover", crop4x(by["card hover"], (W - 240, H - 150, 230, 140))))
        if "card Upload failed" in by:
            picks.append(("Preview status", crop4x(by["card Upload failed"], (W - 240, H - 150, 230, 140))))
        if picks:
            mw = max(im.width for _, im in picks)
            th = sum(im.height + 24 for _, im in picks)
            panel = Image.new("RGB", (mw, th), "#1e1e22")
            pdraw = ImageDraw.Draw(panel)
            yy = 0
            for label, im in picks:
                pdraw.text((8, yy + 5), label, fill="white")
                panel.paste(im, (0, yy + 24))
                yy += im.height + 24
            panel.save(f"{LOOKS}/crops-{LOOK}-{m}.png")
            print("PASS crops", f"{LOOKS}/crops-{LOOK}-{m}.png", len(picks), flush=True)

    # Side-by-side comparison with the clipboard window if rendered in $OUT/live-list-<LOOK>.png or $OUT/live-list.png
    win_path = Path(f"{OUT}/live-list-{LOOK}.png")
    if not win_path.exists() and LOOK == "dark":
        win_path = Path(f"{OUT}/live-list.png")
    shot_ref = shots["R2"][5][1] if len(shots.get("R2", [])) > 5 else None
    if win_path.exists() and shot_ref:
        wim = Image.open(win_path).convert("RGB")
        # R2 is the right half of grim's full-desktop capture (2048..3968)
        if wim.width > 2048:
            wim = wim.crop((2048, 0, wim.width, wim.height))
        sim = Image.open(shot_ref).convert("RGB")
        comp = Image.new("RGB", (wim.width + sim.width + 16, max(wim.height, sim.height) + 28), "#222226")
        cdraw = ImageDraw.Draw(comp)
        cdraw.text((12, 6), f"Clipboard window ({LOOK}, R2)", fill="white")
        cdraw.text((wim.width + 28, 6), f"Screenshot tool ({LOOK}, R2)", fill="white")
        comp.paste(wim, (0, 28))
        comp.paste(sim, (wim.width + 16, 28))
        comp.save(f"{LOOKS}/compare-{LOOK}.png")
        print("PASS compare", f"{LOOKS}/compare-{LOOK}.png", flush=True)


def script():
    global mon
    yield 1.5
    for mon in MONITORS:
        for part in (choosing, editing, card):
            try:
                yield from part()
            except Exception as error:            # one broken state must not cost the rest of the sheet
                print("FAIL", mon, part.__name__, repr(error), flush=True)
                esc()
                p.board.cancel()
                yield 0.5
    sheets()


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        sys.stdout.flush()
        os._exit(0)


pointer = Pointer()
clock.timeout.connect(step)
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
