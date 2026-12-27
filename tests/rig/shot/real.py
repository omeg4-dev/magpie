"""The tool as its own process, driven with real keys and a real pointer only, on both monitors. PASS, FAIL or SKIP per line.

    tests/rig/shot/run.sh real.py [new|old|both] [part-of-a-name…]

What it sees is what a user sees: files in the screenshot folder, the clipboard, which layer surfaces are mapped, the monitor.
`both` runs old then new and prints them side by side; raw verdicts go to $RIG_OUT/real-<kind>.json. Exit 1 on a FAIL of the new tool
(of the old one when only that is asked for).
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import time

from drive import Beat, Under, clock, grim, hyprctl, keep, new_shot, press, preview, row, run_dir, shots, table, tidy, tool_surfaces, wait
from PIL import Image, ImageChops, ImageStat
from stopwatch import Hand, monitors

from magpie.shot.grab import native_rect

OUT = os.environ["RIG_OUT"]
kind = next((a for a in sys.argv[1:] if a in ("new", "old", "both")), "new")
only = [a for a in sys.argv[1:] if a not in ("new", "old", "both")]
results = {"PASS": 0, "FAIL": 0, "SKIP": 0}
lines: list = []                                      # (verdict, name, what was seen)


def say(verdict: str, name: str, *more) -> None:
    results[verdict] += 1
    lines.append((verdict, name, " ".join(str(m) for m in more)))
    print(verdict, name, *more, flush=True)


def check(name: str, ok, *more) -> bool:
    say("PASS" if ok else "FAIL", name, *more)
    return bool(ok)


class World:
    def __init__(self) -> None:
        self.under, self.hand = Under(kind), None
        self.under.start().bind()
        self.hand = Hand()
        self.m = {m["name"]: m for m in monitors()}

    def point(self, mon: str, x: float, y: float) -> tuple[float, float]:
        return self.m[mon]["x"] + x, self.m[mon]["y"] + y

    def go(self, mon: str, x: float = 700, y: float = 500) -> None:
        at = self.point(mon, x, y)
        self.hand.do(Hand.move(at[0] + 2, at[1]), Hand.move(*at), "s 120")
        time.sleep(0.8)                                  # the desktop fades the focus to the window under the pointer: wait it out

    def open(self, mode: str, timeout: float = 4) -> bool:
        press(self.hand, mode)
        got = wait(tool_surfaces, timeout)
        time.sleep(0.5 if mode == "region" else 0.8)
        return bool(got)

    def drag(self, mon: str, a, b, ms: float = 150) -> None:
        a, b = self.point(mon, *a), self.point(mon, *b)
        self.hand.do(Hand.move(*a), "s 30", "d", *Hand.path(a, b, ms), "s 40", "u", "s 40")

    def enter(self) -> str | None:
        have = shots()
        time.sleep(0.4)
        self.hand.do(Hand.tap("Return"))
        return new_shot(have)

    def box(self, mon: str, a, b) -> tuple[int, int, int, int]:
        m = self.m[mon]
        return native_rect(a, b, m["scale"], (m["width"], m["height"]))

    def picture(self, mon: str | None, name: str = "was"):
        return grim(f"{OUT}/{name}.png", mon)

    def reset(self) -> None:
        self.under.close(self.hand)
        wait(lambda: not preview(), 9, 0.1)              # or the next reference picture would have the last preview in it
        if tool_surfaces() or not self.under.alive():
            self.under.stop()
            self.under.start(2).bind()
        time.sleep(0.2)


def differs(a, b) -> int:
    """The largest difference of any channel of any pixel."""
    return max(hi for _, hi in ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getextrema())


def crop(image, box):
    x, y, w, h = box
    return image.crop((x, y, x + w, y + h))


def saved_is(name: str, path: str | None, want, tolerance: int = 0) -> None:
    """The file has the size and the pixels of `want`."""
    if not path:
        check(name, False, "no file")
        return
    with Image.open(path) as im:
        got = im.convert("RGB")
    if got.size != want.size:
        check(name, False, f"size {got.size[0]}x{got.size[1]}, expected {want.size[0]}x{want.size[1]}")
        return
    d = differs(got, want)
    if not check(name, d <= tolerance, f"{got.size[0]}x{got.size[1]}, largest pixel difference {d}"):
        where = ImageChops.difference(got, want).convert("L").point(lambda v: 255 * (v > 0))
        stem = f"{OUT}/real-wrong-{results['FAIL']}"
        got.save(f"{stem}-got.png")
        want.save(f"{stem}-want.png")
        print(f"     where {where.getbbox()}, {where.histogram()[255]} pixels; pictures {stem}-*.png", flush=True)


def clipboard_is(name: str, path: str | None) -> None:
    if not path:
        return
    got = wait(lambda: _clip(path), 3)
    check(name, got)


def _clip(path: str):
    out = subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=5)
    if out.returncode or not out.stdout:
        return False
    try:
        with Image.open(io.BytesIO(out.stdout)) as a, Image.open(path) as b:
            return a.size == b.size and differs(a, b) == 0
    except (OSError, SyntaxError):
        return False


# -- the parts ----------------------------------------------------------------------------------------------


def region_by_drag(w: World) -> None:
    for mon, a, b in (("R1", (500, 250), (1300, 600)), ("R2", (300, 200), (1100, 600))):
        w.go(mon)
        was = w.picture(mon)
        if not check(f"{mon} region: the key opens it", w.open("region")):
            continue
        w.drag(mon, a, b)
        path = w.enter()
        saved_is(f"{mon} region by drag: the file is what was under the drag", path, crop(was, w.box(mon, a, b)))
        clipboard_is(f"{mon} region by drag: the clipboard has the same picture", path)
        w.reset()


def edges_at_fraction(w: World) -> None:
    for n, (a, b) in enumerate((((101, 103), (502, 405)), ((333, 201), (734, 506)), ((0, 0), (603, 303)), ((1402, 851), (2047.9, 1151.9)), ((900, 700), (407, 309)))):
        w.go("R1")
        was = w.picture("R1")
        if not w.open("region"):
            check(f"edges at 1.25, rect {n}: opens", False)
            continue
        w.drag("R1", a, b)
        saved_is(f"edges at 1.25, drag {a} -> {b}", w.enter(), crop(was, w.box("R1", a, b)))
        w.reset()


def _click_window(w: World, mon: str) -> None:
    m = w.m[mon]
    there = [c for c in json.loads(hyprctl("-j", "clients")) if c["monitor"] == m["id"] and c["mapped"] and not c["hidden"]]
    if not there:
        say("SKIP", f"{mon} click on a window: no window on that monitor")
        return
    c = there[-1]
    x, y = c["at"][0] - m["x"], c["at"][1] - m["y"]
    was = w.picture(mon)
    if not w.open("region"):
        check(f"{mon} click on a window: opens", False)
        return
    at = w.point(mon, x + c["size"][0] * 0.55, y + c["size"][1] * 0.8)
    w.hand.do(Hand.move(*at), "s 80", "b", "s 60")
    saved_is(f"{mon} region by click on a window", w.enter(), crop(was, w.box(mon, (x, y), (x + c["size"][0], y + c["size"][1]))))


def region_by_click(w: World) -> None:
    w.go("R1")
    _click_window(w, "R1")
    w.reset()
    w.go("R2")
    extra = Beat("--ears")                              # a window of its own for the second monitor
    try:
        w.go("R2")
        _click_window(w, "R2")
    finally:
        extra.stop()
        w.reset()


def whole_monitor(w: World) -> None:
    for mon in ("R1", "R2"):
        w.go(mon)
        was = w.picture(mon)
        if not check(f"{mon} monitor: the key opens it", w.open("monitor")):
            continue
        saved_is(f"{mon} monitor mode: the file is the whole monitor", w.enter(), was)
        w.reset()


def all_monitors(w: World) -> None:
    w.go("R1")
    was = w.picture(None)
    if not check("all: the key opens it", w.open("all")):
        return
    path = w.enter()
    if not path:
        check("all monitors: the file", False, "no file")
        return
    with Image.open(path) as im:
        got = im.convert("RGB")
    if not check("all monitors: the size grim gives", got.size == was.size, f"{got.size} against {was.size}"):
        return
    r1 = (0, 0, w.m["R1"]["width"], w.m["R1"]["height"])
    check("all monitors: R1 pixel for pixel", differs(got.crop(r1), was.crop(r1)) == 0, f"largest {differs(got.crop(r1), was.crop(r1))}")
    mean = max(ImageStat.Stat(ImageChops.difference(got, was)).mean)
    check("all monitors: the rest close to grim (R2 is scaled up)", mean < 1.5, f"mean difference {mean:.2f}")


def twice_closes(w: World) -> None:
    w.go("R1")
    have = shots()
    if not w.open("region"):
        check("twice: opens", False)
        return
    press(w.hand, "region")
    check("the key pressed twice closes it", wait(lambda: not tool_surfaces(), 2), tool_surfaces())
    time.sleep(0.3)
    check("the key pressed twice saves nothing", shots() == have)


def _works(w: World, name: str) -> None:
    a, b = (420, 220), (1020, 620)
    w.go("R1")
    was = w.picture("R1")
    if not w.open("region"):
        check(name, False, "the key does nothing")
        return
    w.drag("R1", a, b)
    saved_is(name, w.enter(), crop(was, w.box("R1", a, b)))


def ten_fast_presses(w: World) -> None:
    w.go("R1")
    w.hand.do(*[c for _ in range(10) for c in (*Hand.chord("Ctrl+Print"), "s 25")])
    time.sleep(1.5)
    check("ten fast presses: the tool is still there", w.under.alive())
    w.under.close(w.hand)
    check("ten fast presses: nothing stays on the screen after Esc", not tool_surfaces(), tool_surfaces())
    time.sleep(0.5)
    _works(w, "ten fast presses: the next screenshot is right")


def esc_in_movement(w: World) -> None:
    w.go("R1")
    have = shots()
    if w.open("region"):
        a, b = w.point("R1", 400, 300), w.point("R1", 1200, 700)
        w.hand.do(Hand.move(*a), "s 30", "d", *Hand.path(a, b, 80), Hand.down("Esc"), "s 10", Hand.up("Esc"), *Hand.path(b, a, 40))
        closed = wait(lambda: not tool_surfaces(), 2)
        w.hand.do("u")
        time.sleep(0.3)
        check("Esc while dragging: closed, nothing saved", closed and shots() == have, tool_surfaces())
    else:
        check("Esc while dragging: opens", False)
    w.reset()
    w.go("R1")
    if w.open("region"):
        a, b = w.point("R1", 400, 300), w.point("R1", 1200, 700)
        w.hand.do(Hand.move(*a), "s 30", "d", *Hand.path(a, b, 80), "u", "s 40", Hand.tap("Esc"))
        check("Esc while the tools slide out: closed, nothing saved", wait(lambda: not tool_surfaces(), 2) and shots() == have, tool_surfaces())
    w.reset()
    w.go("R1")
    press(w.hand, "region")
    w.hand.do("s 15", Hand.tap("Esc"))
    time.sleep(0.8)
    check("Esc 15 ms after the key: nothing stays", not tool_surfaces(), tool_surfaces())
    w.reset()
    w.go("R1")
    if w.open("monitor"):
        have = shots()
        w.hand.do(Hand.tap("Return"), "s 40", Hand.tap("Esc"))
        check("Esc during the flight: the picture is saved all the same", new_shot(have))
        check("Esc during the flight: the tool is gone", wait(lambda: not tool_surfaces(), 3), tool_surfaces())
    w.reset()
    _works(w, "after all those Esc: the next screenshot is right")


def enter_while_choosing(w: World) -> None:
    for first, then in (("R1", "R1"), ("R1", "R2")):
        w.go(first)
        was = w.picture(then)
        if not w.open("region"):
            check("Enter while choosing: opens", False)
            continue
        w.go(then, 800, 450)
        have = shots()
        w.hand.do(Hand.tap("Return"))
        time.sleep(0.8)
        path = new_shot(have, 0.1) or w.enter()              # the old one saves from the editor, so does the new one: a second Enter
        saved_is(f"Enter while choosing, pointer on {then} (opened on {first}): that monitor", path, was)
        w.reset()


def no_trace_of_preview(w: World) -> None:
    w.go("R1")
    was = w.picture("R1", "without")
    if not w.open("region"):
        check("preview: opens", False)
        return
    w.drag("R1", (500, 250), (1300, 600))
    first = w.enter()
    if not first:
        check("preview: the first screenshot", False)
        return
    seen = wait(preview, 2)
    if not seen:
        say("SKIP", "next screenshot has no trace of the preview: no preview surface (magpie-snap-preview) came up")
        return
    time.sleep(0.25)
    w.go("R1")                                           # the software cursor is part of the picture: put it where `was` has it
    if not w.open("monitor"):
        check("preview: the second screenshot opens", False)
        return
    saved_is("next screenshot while the preview is up: no trace of it", w.enter(), was)


def phase() -> str:
    """What the new tool says it is doing, asked over the rig's bus."""
    got = subprocess.run(["gdbus", "call", "--session", "--dest", os.environ["MAGPIE_SHOT_BUS"], "--object-path", "/dev/omega/MagpieShot", "--method",
                          "dev.omega.MagpieShot.State"], capture_output=True, text=True, timeout=5).stdout.strip()
    return json.loads(got[2:-3]).get("phase", "") if got.startswith("('") else ""


def old_one() -> bool:
    """The old tool's surface: it steps in when the new one does not come."""
    return any("magpie-shot" in name for name in tool_surfaces())


def killed(w: World) -> None:
    if kind == "old":
        say("SKIP", "process killed: the old fallback runs ~/.local/bin/magpie, which the sandbox must not")
        return
    bin_ = run_dir() / "under" / "bin"
    bin_.mkdir(exist_ok=True)
    before_path = os.environ["PATH"]
    ways = {"no unit: client.py starts the process": "exit 1",
            "systemctl starts the service": f'env -u LD_PRELOAD {sys.executable} -m magpie snap >>{w.under.log} 2>&1 </dev/null &\nexit 0',
            "systemctl says yes and nothing comes": "exit 0"}
    try:
        for name, body in ways.items():
            (bin_ / "systemctl").write_text(f'#!/bin/sh\necho "systemctl $*" >> "{os.environ["RIG_CALLS"]}"\n{body}\n')
            (bin_ / "systemctl").chmod(0o755)
            os.environ["PATH"] = f"{bin_}:{before_path}"
            w.under.bind()
            w.under.kill()
            w.go("R1")
            was = w.picture("R1")
            t0 = clock()
            press(w.hand, "region")
            up = wait(tool_surfaces, 12)
            took = (clock() - t0) / 1000
            if check(f"process killed ({name}): the next press still opens it", up, f"after {took:.1f} s"):
                # A process that has just started shows its surfaces once, clear and without input: those are not the tool yet.
                check(f"process killed ({name}): choosing", wait(lambda: phase() == "choose" or old_one(), 6), f"after {(clock() - t0) / 1000:.1f} s")
                time.sleep(1.5 if old_one() else 0.3)    # the old tool, started cold, does not take the pointer at once
                w.drag("R1", (500, 250), (1300, 600))
                got = w.enter()
                if not got:                              # what is on the screen then: nothing, the choosing or the editor
                    print(f"     no file; mapped {tool_surfaces()}; picture real-killed-nofile.png", flush=True)
                    w.picture("R1", "real-killed-nofile")
                saved_is(f"process killed ({name}): and saves", got, crop(was, w.box("R1", (500, 250), (1300, 600))))
            w.under.close(w.hand)
            w.under.stop()
            w.under.start(2)
    finally:
        os.environ["PATH"] = before_path
        w.under.bind()


PARTS = [region_by_drag, edges_at_fraction, region_by_click, whole_monitor, all_monitors, twice_closes, ten_fast_presses, esc_in_movement,
         enter_while_choosing, no_trace_of_preview, killed]


def run(which: str) -> list:
    global kind
    kind = which
    lines.clear()
    for k in results:
        results[k] = 0
    tidy()
    w = World()
    try:
        for part in PARTS:
            if only and not any(o in part.__name__ for o in only):
                continue
            try:
                w.reset()
                part(w)
            except Exception as error:  # noqa: BLE001
                import traceback

                traceback.print_exc()
                check(part.__name__, False, f"{type(error).__name__}: {error}")
        w.reset()
    finally:
        w.under.stop()
        w.hand.stop()
        tidy()
    print(f"{kind}: " + ", ".join(f"{n} {k}" for k, n in results.items()), flush=True)
    keep(f"real-{kind}", lines)
    return list(lines)


def main() -> int:
    got = {which: run(which) for which in (["old", "new"] if kind == "both" else [kind])}
    judged = "new" if "new" in got else "old"
    names = []
    for found in got.values():
        names += [n for _v, n, _m in found if n not in names]
    of = lambda which, name: ", ".join(v for v, n, _m in got.get(which, []) if n == name) or "-"
    rows = [row(n, of("old", n), of("new", n), "pass", "FAIL" not in of(judged, n)) for n in names]
    failed = table(rows, "check")
    print(f"TOTAL {len(rows)} FAIL {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
