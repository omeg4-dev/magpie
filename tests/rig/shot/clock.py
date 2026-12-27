"""The same stopwatch for the old and the new tool, from outside: real key in the nested Hyprland, frames off the monitor, what a
window of the desktop and the clipboard get.

    flock ~/.cache/claude-scratch/magpie/bench.lock tests/rig/shot/run.sh clock.py old|new|both [runs] [--only abde]

One start per tool, one warm-up cycle that is thrown away, then per run two cycles:
    A  region: key -> frozen screen (a), drag, letting go -> tools (b)
    B  whole monitor: Enter -> picture in the clipboard (d) and keys and pointer back to the desktop (c)
The behaviour checks (a drag right after letting go, what Esc leaves behind) are not timings and are done a few times only (b, e).
A target is compared with the worst run (a: median and worst). Exit 1 if a target is missed by the new tool (by the old one in `old`).

All times are CLOCK_MONOTONIC ms. A "frame" is the compositor's own stamp on a captured frame; the nested monitors are headless,
so there is no scan-out after it. Raw numbers go to <rig>/out/clock-<kind>.json.
"""

from __future__ import annotations

import json
import os
import sys
import time

from drive import Beat, Under, clock, grim, keep, layers, new_shot, press, preview, row, shots, spread, table, tidy, tool_surfaces, wait
from stopwatch import Board, Eye, Hand, monitors

from magpie.shot.grab import native_rect

OUT = os.environ["RIG_OUT"]
A, B = (500, 250), (1300, 600)                     # the dragged selection on R1, logical
SWEEP = 600                                        # beat.py: how far the bar goes before it starts again, logical
TRACE = "--trace" in sys.argv


class Rig:
    def __init__(self, under: Under, hand: Hand, beat: Beat) -> None:
        self.under, self.hand, self.beat = under, hand, beat
        self.r1 = monitors()[0]
        x, y, w, h = beat.window()
        self.on_ears = (x + w / 2, y + h / 2)
        self.strip = (0, self.r1["lh"] - 32, 640, 32)

    def rest(self, at=None) -> None:
        """Nothing of the tool on the screen, the pointer where it belongs, the desktop's window has the keys."""
        if tool_surfaces():
            self.under.close(self.hand)
        at = at or self.on_ears
        self.hand.do(Hand.move(at[0] + 1, at[1]), Hand.move(*at), "s 10", "b", "s 60")


def note(found: dict, key: str, value) -> None:
    found.setdefault(key, []).append(value)


def floor(rig: Rig, found: dict) -> None:
    """What the stopwatch itself can tell apart, and what any repaint costs here."""
    rig.rest()
    eye = Eye("R1", rig.strip, 3, bar=8)
    time.sleep(1.0)
    seen = eye.frames()[2:]
    for a, b in zip(seen, seen[1:]):
        note(found, "stopwatch: ms between two captured frames (180 Hz = 5.6)", b.at - a.at)
    for f in seen:
        note(found, "stopwatch: ms from a frame's stamp until the eye has it", f.here - f.at)
    x, y, w, h = rig.beat.window()
    for _ in range(20):
        eye = Eye("R1", (x, y, w, h), 2, points=[(x + w / 2, y + h / 2)])
        time.sleep(0.08)
        t0 = rig.hand.do(Hand.tap("Tab"))[0].at
        time.sleep(0.12)
        hit = next((f for f in eye.frames() if f.at > t0 and f.colours != eye.first.colours), None)
        if hit:
            note(found, "floor: key -> an ordinary window's repaint is on screen", hit.at - t0)


def a_frozen(rig: Rig, found: dict) -> bool:
    """Key -> frozen screen. Leaves the tool open, still choosing; False if it did not come up."""
    rig.rest((900, 500))
    if tool_surfaces() or sum(names.count("rig-strip") for names in layers().values()) != 1:
        raise RuntimeError(f"the desk is not clean: {layers()}")
    x, y, w, h = rig.strip
    eye = Eye("R1", rig.strip, 4, bar=8, points=[(x + 626, y + 25)])
    time.sleep(0.12)
    t0 = press(rig.hand, "region")
    time.sleep(0.4 if rig.under.kind == "new" else 0.6)
    seen = eye.frames()
    period = SWEEP * eye.size[0] / w
    last_live, prev = None, None
    for n, f in enumerate(seen):
        if f.bar < 0:
            continue
        if f.at > t0 and int(f.colours[0][2:4], 16) < 250:
            break                                   # dimmed: only ever drawn over the frozen picture, and a dimmed bar is misread
        if prev is not None and 0.5 < (f.bar - prev) % period < period / 2:
            last_live = n
        prev = f.bar
    def trace() -> None:                              # every frame the eye got, for a run that looks wrong
        for f in seen:
            if f.at > t0 - 12:
                print(f"    {f.at - t0:7.1f} bar {f.bar:6.1f} patch {f.colours[0]}", flush=True)

    if TRACE:
        trace()
    if any(int(f.colours[0][2:4], 16) < 250 for f in seen if f.at < t0):
        note(found, "a FAILED (the screen was already dimmed before the key)", 1)
        return False
    if last_live is None or last_live + 1 >= len(seen) or not tool_surfaces():
        note(found, "a FAILED", 1)
        return False
    held = seen[last_live + 1].bar                  # what the frozen picture shows: which live frame was that?
    taken = [f for f in seen[:last_live + 1] if f.bar >= 0 and abs((f.bar - held + period / 2) % period - period / 2) < 3]
    if taken:
        note(found, "a key -> the moment the frozen picture was taken", taken[-1].at - t0)
    note(found, "a key -> last frame in which the desktop still moved", seen[last_live].at - t0)
    note(found, "a key -> frozen screen on the monitor (first still frame)", seen[last_live + 1].at - t0)
    if seen[last_live + 1].at - t0 > 70 and not TRACE:
        trace()
    dim = next((f for f in seen if f.at > t0 and int(f.colours[0][2:4], 16) < 250), None)
    if dim:
        note(found, "a key -> first dimmed frame", dim.at - t0)
    return True


def drag(rig: Rig) -> None:
    """A selection from A to B, the button still held."""
    rig.hand.do(Hand.move(*A), "s 30", "d", *Hand.path(A, B, 150), "s 150")


def select(rig: Rig) -> bool:
    """Region, dragged from A to B, the button still held."""
    rig.rest((900, 500))
    press(rig.hand, "region")
    if not wait(tool_surfaces, 3):
        return False
    time.sleep(0.4)
    drag(rig)
    return True


def b_tools(rig: Rig, found: dict) -> None:
    """Letting go -> tools. The selection is already open (after a_frozen)."""
    drag(rig)
    eye = Eye("R1", (A[0], B[1] + 30, B[0] - A[0] - 250, 1090 - B[1] - 30), 4)
    time.sleep(0.03)
    t0 = rig.hand.do("u")[0].at
    time.sleep(0.3)
    hit = next((f for f in eye.frames() if f.at > t0 and f.changed > 5000), None)
    if hit:
        note(found, "b letting go -> first frame with tools below the cut-out", hit.at - t0)
    else:
        note(found, "b FAILED (nothing came below the cut-out)", 1)


def b_keys(rig: Rig, found: dict, run: int, pause: float = 0) -> None:
    """A tool key and a drag right after letting go, without a pause. With a pause it is the control: the same hands must leave a mark."""
    key = "ar"[run % 2]
    rig.rest((900, 500))
    before = grim(f"{OUT}/before.png", "R1")
    have = shots()
    if not select(rig):
        return
    p, q = (700, 400), (1150, 560)             # inside the picture, both where the new tool leaves it and where the old one centres it
    rig.hand.do("u", f"s {pause}", Hand.down(key), Hand.up(key), Hand.move(*p), "d", *Hand.path(p, q, 60), "u", "s 500", Hand.tap("Return"))
    path = new_shot(have, 4)
    label = f"b key {key.upper()} and a drag {'600 ms' if pause else 'at once'} after letting go: mark in the file" + (" (control)" if pause else "")
    if not path:
        note(found, label, False)
        return
    from PIL import Image, ImageChops

    k = rig.r1["scale"]
    box = native_rect(A, B, k, (rig.r1["width"], rig.r1["height"]))
    was = before.crop((box[0], box[1], box[0] + box[2], box[1] + box[3]))
    with Image.open(path) as saved:
        if saved.size != was.size:
            note(found, label, False)
            return
        diff = ImageChops.difference(saved.convert("RGB"), was).convert("L").point(lambda v: 255 * (v > 40))
    bbox = diff.getbbox()
    mark = bool(bbox) and bbox[2] - bbox[0] > (q[0] - p[0]) * k * 0.6 and bbox[3] - bbox[1] > (q[1] - p[1]) * k * 0.6
    if mark and key == "r":                        # a box has nothing in the middle, an arrow or a selection would
        mid = ((bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2)
        mark = not diff.crop((mid[0] - 20, mid[1] - 20, mid[0] + 20, mid[1] + 20)).getbbox()
    note(found, label, mark)


def edit_whole(rig: Rig) -> bool:
    """Super+Print: the whole of R1 in the editor, the pointer over the desktop's window."""
    rig.rest()
    press(rig.hand, "monitor")
    if not wait(tool_surfaces, 3):
        return False
    time.sleep(0.4)
    return True


def stream(at, taps: int = 40) -> list[str]:
    """Typing and pointer movement: a tap and a motion every 2 ms or so."""
    out = []
    for n in range(taps):
        out += [Hand.down("j"), Hand.move(at[0] + n % 7 * 3, at[1]), "s 2", Hand.up("j"), Hand.move(at[0] - n % 5 * 3, at[1] + 2), "s 2"]
    return out


def given_back(rig: Rig, found: dict, key: str, label: str, heard: int, sent: list, settle: float = 0.25) -> None:
    """Which of the keys and pointer moves sent after `key` was let go reached the desktop's window."""
    t0 = next(s.at for s in sent if s.what == Hand.up(key))
    time.sleep(settle)
    events = rig.beat.events()[heard:]
    code = int(Hand.down("j").split()[1])
    typed = [at for at, what, c in events if what == "press" and c == code]
    moved = [at for at, what, _ in events if what == "move" and at > t0]
    sent_keys = [s.at for s in sent if s.what == Hand.down("j")]
    if typed:
        note(found, f"{label} -> first key the desktop's window got", typed[0] - t0)
    else:
        note(found, f"{label} FAILED (no key ever arrived)", 1)
    if moved:
        note(found, f"{label} -> first pointer move it got", moved[0] - t0)
    note(found, f"{label}: keys lost of {len(sent_keys)}", len(sent_keys) - len(typed))
    if any(what == "release" and c == int(Hand.up(key).split()[1]) for _, what, c in events):
        note(found, f"{label}: the release leaked into the window", 1)


def d_enter(rig: Rig, found: dict, board: Board) -> None:
    """One Enter, two numbers: the desktop takes input again (c), the whole picture is in the clipboard (d)."""
    if not edit_whole(rig):
        note(found, "d FAILED (nothing came up)", 1)
        return
    while board.next(0.01):
        pass
    heard = len(rig.beat.events())
    sent = rig.hand.do(Hand.down("Return"), "s 40", Hand.up("Return"), *stream(rig.on_ears))
    t0 = next(s.at for s in sent if s.what == Hand.up("Return"))
    got = board.next(5)
    if not got:
        note(found, "d FAILED (nothing arrived in the clipboard)", 1)
    elif not got.whole or (got.w, got.h) != (rig.r1["width"], rig.r1["height"]):
        note(found, f"d FAILED (clipboard {got.w}x{got.h}, whole={got.whole})", 1)
    else:
        note(found, "d Enter -> whole R1 picture read from the clipboard", got.read - t0)
        note(found, "d size of that picture, kB", got.size / 1000)
    given_back(rig, found, "Return", "c Enter", heard, sent)


def e_esc(rig: Rig, found: dict) -> None:
    """Esc: input back, and nothing of the tool left on the monitor (above the corner where the preview of the last save lies)."""
    rig.rest()
    rig.hand.do(Hand.move(rig.on_ears[0] + 1, rig.on_ears[1]), Hand.move(*rig.on_ears), "s 300")     # the pointer, which pictures show
    eye = Eye("R1", (0, 0, rig.r1["lw"], 950), 8)
    time.sleep(0.1)
    press(rig.hand, "region")
    if not wait(tool_surfaces, 3):
        eye.stop()
        note(found, "e FAILED (nothing came up)", 1)
        return
    time.sleep(0.4)
    rig.hand.do(Hand.move(*A), "s 30", "d", *Hand.path(A, B, 150), "s 100", "u", "s 400")
    rig.hand.do(Hand.move(rig.on_ears[0] + 1, rig.on_ears[1]), Hand.move(*rig.on_ears), "s 300")     # back where it was at first
    heard = len(rig.beat.events())
    sent = rig.hand.do(Hand.down("Esc"), "s 40", Hand.up("Esc"), *stream(rig.on_ears))
    t0 = next(s.at for s in sent if s.what == Hand.up("Esc"))
    given_back(rig, found, "Esc", "e Esc", heard, sent, 0.5)
    rig.hand.do(Hand.move(*rig.on_ears), "s 300")          # the typing moved the pointer off the spot the first frame has it on
    seen = eye.frames()
    after = [f for f in seen if f.at > t0]
    there = [n for n, f in enumerate(after) if f.unlike > 1000]      # less than that is the pointer, moved by the typing
    if not any(f.unlike > 1000 for f in seen):
        note(found, "e FAILED (the eye never saw the tool)", 1)
    elif after[-1].unlike > 0:                                       # with the pointer back, not one pixel may be left
        note(found, "e FAILED (something stays on the monitor)", after[-1].unlike)
    else:
        note(found, "e Esc -> nothing of the tool on the monitor any more", after[there[-1] + 1 if there else 0].at - t0)


def cycle_a(rig: Rig, found: dict, parts: str) -> None:
    if "a" in parts or "b" in parts:
        if "a" in parts:
            up = a_frozen(rig, found)
        else:
            rig.rest((900, 500))
            press(rig.hand, "region")
            up = bool(wait(tool_surfaces, 3))
            time.sleep(0.4)
        if up and "b" in parts:
            b_tools(rig, found)


def step(rig: Rig, found: dict, name: str, call) -> None:
    try:
        call()
    except Exception as error:  # noqa: BLE001 - one broken run is a number too
        import traceback

        traceback.print_exc()
        note(found, f"{name} FAILED ({type(error).__name__}: {str(error)[:80]})", 1)
    if not rig.under.alive():
        note(found, f"{name} FAILED (the tool died, see {rig.under.log})", 1)
        rig.under.start().bind()


def over_preview(rig: Rig, found: dict) -> None:
    """A second screenshot while the last one's preview is still in the corner: the tool has to take that off the screen first."""
    if not edit_whole(rig):
        return
    have = shots()
    rig.hand.do(Hand.tap("Return"))
    new_shot(have, 4)
    time.sleep(0.5)
    alone: dict = {}
    a_frozen(rig, alone)
    for key, values in alone.items():
        if key == FROZEN:
            found.setdefault("a2 key -> frozen with the last preview still in the corner", []).extend(values)


def rounds(rig: Rig, found: dict, board: Board, runs: int, parts: str, say: str = "") -> None:
    """Every part in a block of its own, so that the preview of a save is never in the picture of a part that does not ask for it."""
    def block(name: str, times: int, call) -> None:
        for n in range(times):
            step(rig, found, name, lambda: call(n))
        if say:
            print(f"  {say}: {name} done", flush=True)

    block("a b", runs if "a" in parts or "b" in parts else 0, lambda n: cycle_a(rig, found, parts))
    if "e" in parts:                                 # before anything is saved: no preview yet
        block("e", min(runs, 3), lambda n: e_esc(rig, found))
    block("d c", runs if "d" in parts else 0, lambda n: d_enter(rig, found, board))
    if "a" in parts:
        block("a2", min(runs, 3), lambda n: over_preview(rig, found))
    if "b" in parts:
        block("b keys", min(runs, 2), lambda n: b_keys(rig, found, n))
        block("b control", 1, lambda n: b_keys(rig, found, n, 600))


def measure(kind: str, runs: int, only: str) -> dict:
    tidy()
    found: dict = {}
    beat = Beat("--strip", "--ears")
    hand = Hand()
    under = Under(kind)
    board = None
    try:
        under.start(2.0).bind()
        rig = Rig(under, hand, beat)
        board = Board()
        step(rig, {}, "warm-up", lambda: cycle_a(rig, {}, only))       # once, thrown away
        step(rig, {}, "warm-up", lambda: d_enter(rig, {}, board))
        wait(lambda: not preview(), 9, 0.1)
        floor(rig, found)
        rounds(rig, found, board, runs, only, kind)
        under.close(hand)
    finally:
        under.stop()
        for thing in (beat, board, hand):
            if thing:
                thing.stop()
        tidy()
    keep(f"clock-{kind}", found)
    return found


FROZEN = "a key -> frozen screen on the monitor (first still frame)"
TOOLS = "b letting go -> first frame with tools below the cut-out"
INPUT = "c Enter -> first key the desktop's window got"
CLIP = "d Enter -> whole R1 picture read from the clipboard"
SIZE = "d size of that picture, kB"


def judge(key: str, values, results: dict) -> tuple[str, bool | None]:
    """The target of a line, and whether these values meet it."""
    if key == FROZEN:
        s = spread(values or [])
        return "median <= 40, worst <= 70", bool(values) and s["median"] <= 40 and s["max"] <= 70
    for name, limit in ((TOOLS, 17), (INPUT, 17), (CLIP, 150)):
        if key == name:
            return f"worst <= {limit}", bool(values) and max(values) <= limit
    if key == SIZE:
        old = results.get("old", {}).get(SIZE)
        if not old or not values:
            return "<= old + 20 %", None
        return f"<= {1.2 * spread(old)['median']:.0f}", spread(values)["median"] <= 1.2 * spread(old)["median"]
    if " FAILED" in key or "leaked" in key:
        return "never", not values
    if "mark in the file" in key:
        return "every time", bool(values) and all(values)
    return "", None


def show(values) -> str | list | None:
    if values is None:
        return None
    if isinstance(values[0], bool):
        return f"{sum(values)}/{len(values)}"
    return values


def report(results: dict[str, dict], only: str) -> int:
    keys = []
    for found in results.values():
        keys += [k for k in found if k not in keys]
    for letter, key in (("a", FROZEN), ("b", TOOLS), ("d", INPUT), ("d", CLIP), ("d", SIZE)):   # no numbers is a FAIL, not a missing line
        if letter in only and key not in keys:
            keys.append(key)
    keys.sort(key=lambda k: (k.split()[0] not in ("stopwatch:", "floor:"), k.split()[0]))
    judged = "new" if "new" in results else "old"
    rows = []
    for key in keys:
        target, ok = judge(key, results[judged].get(key), results)
        if " FAILED" in key and not results[judged].get(key):
            ok = None
        rows.append(row(key, show(results.get("old", {}).get(key)), show(results.get("new", {}).get(key)), target, ok))
    return table(rows, "ms: median / p95 / worst (runs)")


def main(argv: list[str]) -> int:
    which = argv[0] if argv else "both"
    runs = int(argv[1]) if len(argv) > 1 and argv[1].isdigit() else 20
    only = argv[argv.index("--only") + 1] if "--only" in argv else "abde"
    begin = time.monotonic()
    results, broken = {}, 0
    for kind in (["old", "new"] if which == "both" else [which]):
        try:
            results[kind] = measure(kind, runs, only)
        except Exception as error:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            print(f"FAIL {kind}: {error}")
            broken += 1
    failed = report(results, only) if results else 0
    keep("clock", results)
    print(f"load average (1, 5, 15 min): {' '.join(str(round(x, 1)) for x in os.getloadavg())}; took {time.monotonic() - begin:.0f} s; "
          f"{failed} targets missed")
    return 1 if failed or broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
