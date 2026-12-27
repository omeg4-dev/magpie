"""The view at 100 % against the saved file, for the new tool: every style and mark on a light and a dark page, drawn with real keys and a
real pointer. Prints the largest difference of any pixel, then runs the same comparison of the old tool (tests/rig/same.py).

    RIG_BARE=1 tests/rig/shot/run.sh same.py [new|old|both]

Table old | new | target: the new tool passes if no difference is larger than the old tool's worst (taken from this run, else from the
last `old` run in this rig, $RIG_OUT/same-old.json; with neither, only 0 passes). Exit 1 on a FAIL.

"View" is grim of the monitor where the cut-out rests; "file" is what Enter wrote. The pointer is not in grim's picture.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from drive import HERE, Beat, Under, grim, keep, new_shot, press, row, shots, table, tidy, tool_surfaces, wait
from PIL import Image, ImageChops
from stopwatch import Hand

from magpie.shot.grab import native_rect
from magpie.shot.shapes import STYLES

OUT = os.environ["RIG_OUT"]
A, B = (200, 100), (1400, 820)                  # logical on R1: 1500x900 native, the size the old comparison uses
K = 1.25


def sheet(hand: Hand, colour: str) -> None:
    """Ten styles of arrow and circle, then every other mark, as tests/rig/same.py lays them out (there in picture pixels)."""
    at = lambda x, y: (A[0] + x / K, A[1] + y / K)

    def drag(points) -> None:
        pts = [at(*p) for p in points]
        hand.do(Hand.move(*pts[0]), "s 8", "d", *[c for p in pts[1:] for c in ("s 4", Hand.move(*p))], "s 8", "u", "s 40")

    def tool(key: str, restyle: bool = False) -> None:
        hand.do(Hand.tap("v"), "s 20", Hand.tap(key), *(["s 20", Hand.tap(key)] if restyle else []), "s 20", Hand.tap(colour), "s 40")

    for key, x in (("a", 60), ("o", 700)):
        for i in range(len(STYLES)):
            tool(key, restyle=i > 0)
            y = 40 + 85 * i
            if key == "a":
                drag([(x + 14 * n, y + 70 - 0.28 * n * (30 - n) * 0.5 - n) for n in range(31)])
            else:
                drag([(x, y), (x + 120, y + 40), (x + 300.4, y + 70.7)])
    for n, key in enumerate("rlphnbxd"):
        tool(key)
        drag([(1100, 40 + 100 * n), (1200, 70 + 100 * n), (1400, 110 + 100 * n)])
    tool("t")
    hand.do(Hand.move(*at(480, 860)), "s 20", "b", "s 200", *[c for ch in "magpie" for c in (Hand.tap(ch), "s 15")], Hand.tap("Esc"), "s 100")
    hand.do(Hand.tap("v"), "s 100", Hand.move(*at(560, 20)), "s 20", "b", "s 100")          # nothing selected any more


def one(under: Under, hand: Hand, ground: str, colour: str) -> tuple[int, str] | None:
    under.close(hand)
    hand.do(Hand.move(700, 500), "s 100")
    before = grim(f"{OUT}/same-before.png", "R1")
    press(hand, "region")
    if not wait(tool_surfaces, 4):
        return None
    time.sleep(0.5)
    hand.do(Hand.move(*A), "s 30", "d", *Hand.path(A, B, 150), "s 40", "u", "s 600")
    sheet(hand, colour)
    time.sleep(1.0)                                  # tools and lift at rest
    hand.do(Hand.move(1900, 1100), "s 300")
    seen = grim(f"{OUT}/same-{ground}-{colour}.png", "R1")
    have = shots()
    hand.do(Hand.tap("Return"))
    path = new_shot(have)
    if not path:
        return None
    x, y, w, h = native_rect(A, B, K, (2560, 1440))
    with Image.open(path) as im:
        file = im.convert("RGB")
    plain = before.crop((x, y, x + w, y + h))
    if file.size != (w, h):
        return 255, f"the file is {file.size}, the cut-out {w}x{h}"
    marks = sum(ImageChops.difference(file, plain).convert("L").histogram()[30:])
    if marks < 2000:
        return -1, "no marks in the file"
    d = ImageChops.difference(seen.crop((x, y, x + w, y + h)), file)
    most = max(hi for _, hi in d.getextrema())
    grey = d.convert("L").point(lambda v: 255 * (v > 3))
    off = sum(d.convert("L").histogram()[4:])
    inner = d.crop((24, 24, w - 24, h - 24))
    return most, (f"{marks} pixels of marks; off by more than 3: {off}, where {grey.getbbox()}; "
                  f"inside a 24 px rim: largest {max(hi for _, hi in inner.getextrema())}")


def new() -> dict:
    got_all: dict = {}
    tidy()
    worst, drawn = 0, False
    under, hand = Under("new"), None
    try:
        for ground in ("light", "dark"):
            beat = Beat("--page", ground)
            under.start().bind()
            hand = hand or Hand()
            for colour in "157":                     # red, light blue, purple as in the old comparison
                got = one(under, hand, ground, colour)
                if got is None:
                    print(f"SKIP {ground} colour {colour}: the tool did not come up or saved nothing", flush=True)
                elif got[0] < 0:
                    print(f"SKIP {ground} colour {colour}: {got[1]} (the new tool draws nothing yet?)", flush=True)
                else:
                    drawn = True
                    got_all[f"{ground} colour {colour}"] = got[0]
                    worst = max(worst, got[0])
                    print(f"new {ground} colour {colour}: largest difference {got[0]}; {got[1]}", flush=True)
            under.close(hand)
            under.stop()
            beat.stop()
    finally:
        under.stop()
        if hand:
            hand.stop()
        tidy()
    print(f"new tool, largest difference: {worst}" if drawn else "new tool: SKIP, nothing to compare yet", flush=True)
    keep("same-new", got_all)
    return got_all


def old() -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONPATH", "MAGPIE_CONFIG", "XDG_STATE_HOME", "XDG_CACHE_HOME")}
    # tests/rig/run.sh wants the compositor as up.sh left it
    env.update(XDG_RUNTIME_DIR=os.environ["HYPR_REAL_RUNTIME"], GSK_RENDERER="gl")
    env["MAGPIE_QUIET"] = os.environ["MAGPIE_QUIET"]
    run = subprocess.run(["timeout", "-k", "3", "200", str(HERE.parent / "run.sh"), "same.py"], env=env, capture_output=True, text=True)
    for line in run.stdout.splitlines():
        if line.startswith(("light", "dark", "largest")):
            print("old", line)
    found = {f"{g} colour {int(k)}": int(v) for g, k, v in re.findall(r"^(light|dark)\s+colour (\d): zoom .*? largest (\d+)", run.stdout, re.M)}
    got = re.search(r"largest difference (\d+)", run.stdout)
    print(f"old tool, largest difference: {got[1]}" if got else f"old tool: SKIP, its comparison failed:\n{run.stderr[-1500:]}", flush=True)
    if got:
        found["worst"] = int(got[1])
        keep("same-old", found)
    return found


def main(which: str) -> int:
    before = old() if which in ("old", "both") else None
    after = new() if which in ("new", "both") else None
    if before is None:
        path = Path(OUT) / "same-old.json"
        before = json.loads(path.read_text()) if path.is_file() else {}
    limit = before.get("worst", 0)
    rows = []
    # The old script names its colours 0, 4 and 6 (positions in the palette); the keys pressed here are 1, 5 and 7.
    for ground in ("light", "dark"):
        for colour in "157":
            name = f"{ground} colour {colour}"
            o = before.get(f"{ground} colour {int(colour) - 1}")
            n = None if after is None else after.get(name)
            ok = None if after is None else n is not None and n <= limit
            rows.append(row(name, None if o is None else str(o), None if n is None else str(n), f"<= {limit}", ok))
    if after is None:
        rows.append(row("old comparison ran", str(limit) if before else None, None, "", bool(before)))
    failed = table(rows, "largest difference, view at 100 % vs file")
    print(f"TOTAL {len(rows)} FAIL {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main((sys.argv[1:] or ["both"])[0]))
