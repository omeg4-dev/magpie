"""Work per frame and dropped frames while something moves, on R1 (180 Hz) and R2 (240 Hz).

    flock ~/.cache/claude-scratch/magpie/bench.lock tests/rig/shot/run.sh frames.py old|new|both [--outside] [--profile]

Two measurements:
  outside  both tools, each its own process: a real pointer drags a selection and an arrow round in a circle, and the stopwatch counts the
           frames the compositor showed in a box round the moving end. "dropped" is refreshes without a new picture.
  inside   the new tool only, run in this process so that its frames can be timed where they are made ("work": Board.flush, which paints
           the marks, plus afterAnimating to afterRendering; "interval": swap to swap). The old tool is GTK and has no such signals to hook from outside it, so its work per
           frame cannot be measured the same way. The hooks are Python on the thread that draws, so the figures include some of the measuring.
--outside leaves the inside part out, --profile runs the inside part under cProfile and prints where the thread that draws spends its time.
Targets: work p95 <= 4 ms while dragging, no dropped frames at 180 Hz. Raw numbers: $RIG_OUT/frames.json. Exit 1 on a FAIL.
"""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import time

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402  (first: it sets Qt's environment)
from PySide6 import QtCore, QtQuick  # noqa: E402

from drive import Under, keep, press, row, spread, table, tidy, tool_surfaces, wait  # noqa: E402
from magpie.shot import output  # noqa: E402
from stopwatch import Eye, Hand, clock  # noqa: E402

output.IGNORE_FLAG = __import__("pathlib").Path(os.environ["MAGPIE_QUIET"])
DIRECT = QtCore.Qt.ConnectionType.DirectConnection
PERIOD = {"R1": 1000 / 180, "R2": 1000 / 240}
MONITORS = (("R1", 0, 2048, 1152), ("R2", 2048, 1920, 1080))
INSIDE: dict = {}                                    # "R1 a dragging a selection" -> numbers of the inside part
FLUSHES: list = []                                   # (when it ended, ms) of every Board.flush: it runs before afterAnimating is heard here


def with_flush(work: list) -> list:
    """Each frame's scene time plus what the board did for that frame before it (painting the marks)."""
    out, before = [], 0.0
    for at, w in work:
        out.append((at, w + sum(ms for t, ms in FLUSHES if before < t <= at)))
        before = at
    return out


def time_the_board() -> None:
    from magpie.snap import board

    real = board.Board.flush

    def timed(self, *args, **kwargs):
        t = clock()
        try:
            return real(self, *args, **kwargs)
        finally:
            FLUSHES.append((clock(), clock() - t))

    board.Board.flush = timed


class Frames:
    def __init__(self, win, label: str) -> None:
        self.label, self.work, self.swaps, self._from = label, [], [], 0.0
        win.afterAnimating.connect(self._begin)
        win.afterRendering.connect(self._end, DIRECT)
        win.frameSwapped.connect(self._swap, DIRECT)

    def _begin(self) -> None:
        self._from = clock()

    def _end(self) -> None:
        now = clock()
        if self._from:
            self.work.append((now, now - self._from))

    def _swap(self) -> None:
        self.swaps.append(clock())


def report(name: str, mon: str, hooked: dict, start: float, end: float) -> None:
    period = PERIOD[mon]
    best = None
    for f in hooked.values():
        if not f.label.startswith(mon):
            continue
        work = [w for at, w in with_flush(f.work) if start <= at <= end]
        swaps = [s for s in f.swaps if start <= s <= end]
        if best is None or len(work) > len(best[1]):
            best = (f.label, work, swaps)
    if not best or len(best[1]) < 3:
        print(f"SKIP {mon} {name}: {len(best[1]) if best else 0} frames drawn while it should move", flush=True)
        return
    label, work, swaps = best
    gaps = [b - a for a, b in zip(swaps, swaps[1:])]
    dropped = sum(max(0, round(g / period) - 1) for g in gaps if g > 1.5 * period)
    w, g = spread(work), spread(gaps)
    INSIDE[f"{mon} {name}"] = {"work": work, "intervals": gaps, "dropped": dropped, "frames": len(work)}
    print(f"{mon} {name:32} [{label}] frames {len(work):4} of {round((end - start) / period):4} refreshes | work ms {w['median']:5.2f} / "
          f"{w['p95']:5.2f} / {w['max']:6.2f} | interval ms {g['median']:5.2f} / {g['p95']:5.2f} / {g['max']:6.2f} | dropped {dropped}", flush=True)


def circle(cx: float, cy: float, ms: float = 900, radius: float = 50, step: float = 2.0) -> list[str]:
    out = []
    for i in range(1, round(ms / step) + 1):
        a = 2 * math.pi * 2 * i * step / ms
        out += [f"s {step}", Hand.move(cx + radius * math.sin(a), cy + radius * (1 - math.cos(a)))]
    return out


def outside(kind: str) -> dict:
    """What the compositor showed while the far end of a selection and of an arrow went round."""
    tidy()
    found: dict = {}
    under, hand = Under(kind), None
    try:
        under.start().bind()
        hand = Hand()
        for mon, ox, _lw, _lh in MONITORS:
            a, b = (ox + 400, 250), (ox + 1200, 650)
            box = (int(b[0] - ox) - 80, int(b[1]) - 40, 160, 180)
            for name, mode, tool in (("a dragging a selection", "region", None), ("b drawing an arrow", "monitor", "a")):
                under.close(hand)
                hand.do(Hand.move(ox + 900, 500), "s 300")
                press(hand, mode)
                if not wait(tool_surfaces, 4):
                    continue
                time.sleep(0.8)
                if tool:
                    hand.do(Hand.tap(tool), "s 100")
                hand.do(Hand.move(*a), "s 30", "d", *Hand.path(a, b, 250), "s 200")
                eye = Eye(mon, box, 6)
                time.sleep(0.1)
                sent = hand.do(*circle(*b))
                time.sleep(0.1)
                seen = eye.frames()
                hand.do("u")
                moves = [x.at for x in sent if x.what.startswith("m ")]
                start, end = moves[0] + 30, moves[-1]
                times = [f.at for f in seen if start <= f.at <= end and f.changed > 0]
                gaps = [q - p for p, q in zip(times, times[1:])]
                period = PERIOD[mon]
                found[f"{mon} {name}"] = {"frames": len(times), "refreshes": round((end - start) / period), "intervals": gaps,
                                          "dropped": sum(max(0, round(g / period) - 1) for g in gaps if g > 1.5 * period)}
        under.close(hand)
    finally:
        under.stop()
        if hand:
            hand.stop()
        tidy()
    return found


def main() -> None:
    tidy()
    program.lean()
    if os.environ.get("RIG_SLOW"):
        import measure_slow

        measure_slow.apply()
    time_the_board()
    p = program.Program()
    assert p.answer_the_door(), "the name is taken"
    under = Under("new").bind()
    hand = Hand()
    hooked: dict = {}

    def hook() -> None:
        stages = {s.win: s.name for s in p.snap.stages}
        for win in p.app.allWindows():
            if isinstance(win, QtQuick.QQuickWindow) and win not in hooked and win.screen():
                label = f"{win.screen().name()} {'stage' if win in stages else 'preview/other'}"
                hooked[win] = Frames(win, label)

    watch = QtCore.QTimer(interval=5)
    watch.timeout.connect(hook)

    def phase_is(name: str, limit: float = 4):
        end = time.monotonic() + limit
        while p.snap.phase != name and time.monotonic() < end:
            yield 0.02
        return p.snap.phase == name

    def idle():
        if p.snap.phase != "idle":
            hand.send(Hand.tap("Esc"))
            yield 0.3
            hand.done()
        yield 0.6

    def done(extra: float):
        yield extra
        return hand.done()

    def script():
        yield 3.0
        hook()
        watch.start()
        print("(median / p95 / max)", flush=True)
        for mon, ox, lw, lh in (("R1", 0, 2048, 1152), ("R2", 2048, 1920, 1080)):
            a, b = (ox + 300, 200), (ox + 1500, 800)
            hand.send(Hand.move(ox + 900, 500), "s 100")
            yield from done(0.3)
            # (a) dragging a selection, (c) the tools coming out
            press(hand, "region")
            if not (yield from phase_is("choose")):
                print(f"SKIP {mon}: the key does not open the selection (phase {p.snap.phase})", flush=True)
                continue
            yield 0.6
            hand.send(Hand.move(*a), "s 30", "d")
            yield from done(0.2)
            hand.send(*Hand.path(a, b, 1000))
            sent = yield from done(1.6)
            moves = [s.at for s in sent if s.what.startswith("m ")]
            report("a dragging a selection", mon, hooked, moves[0], moves[-1])
            hand.send("u")
            up = (yield from done(0.7))[0].at
            report("c tools sliding out (200 ms)", mon, hooked, up, up + 200)
            yield from idle()
            # (b) an arrow across the whole monitor, (d) the flight
            press(hand, "monitor")
            if not (yield from phase_is("edit")):
                print(f"SKIP {mon}: the key does not open the editor (phase {p.snap.phase})", flush=True)
                continue
            yield 0.8
            hand.send(Hand.tap("a"), "s 50", Hand.move(ox + 60, 60), "s 30", "d")
            yield from done(0.3)
            hand.send(*Hand.path((ox + 60, 60), (ox + lw - 60, lh - 120), 1000))
            sent = yield from done(1.6)
            moves = [s.at for s in sent if s.what.startswith("m ")]
            report("b drawing an arrow across", mon, hooked, moves[0], moves[-1])
            hand.send("u")
            yield from done(0.5)
            hand.send(Hand.down("Return"), "s 30", Hand.up("Return"))
            sent = yield from done(1.0)
            t0 = sent[-1].at
            report("d the flight (300 ms)", mon, hooked, t0, t0 + 300)
            yield from idle()

    steps, timer = script(), QtCore.QTimer(singleShot=True, timerType=QtCore.Qt.TimerType.PreciseTimer)

    def end(code: int) -> None:
        under.unbind()
        hand.stop()
        tidy()
        sys.stdout.flush()
        sys.stderr.flush()
        keep("frames-inside", INSIDE)
        sys.stdout.flush()
        os._exit(code)

    def step() -> None:
        try:
            timer.start(round(next(steps) * 1000))
        except StopIteration:
            end(0)
        except BaseException:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            end(1)

    timer.timeout.connect(step)
    QtCore.QTimer.singleShot(0, p.snap.warm)
    QtCore.QTimer.singleShot(100, step)
    QtCore.QTimer.singleShot(60_000, lambda: end(2))
    p.app.exec()


def judge(kinds: list, out: dict, inside: dict) -> int:
    rows = []
    for mon, *_ in MONITORS:
        for name in ("a dragging a selection", "b drawing an arrow"):
            key = f"{mon} {name}"
            seen = {k: out.get(k, {}).get(key) for k in kinds}
            judged = seen.get("new" if "new" in kinds else "old")
            text = lambda d: None if d is None else f"{d['dropped']} dropped, {d['frames']}/{d['refreshes']}"
            rows.append(row(f"{key}: on screen (frames/refreshes)", text(seen.get("old")), text(seen.get("new")),
                            "0 dropped" if mon == "R1" else "", None if mon != "R1" else bool(judged and judged["frames"] > 20 and not judged["dropped"])))
    for key, d in inside.items():
        mon, letter = key.split()[0], key.split()[1]
        dragging = letter in ("a", "b")
        ok = spread(d["work"])["p95"] <= 4 if dragging else None
        arrow = key.replace(" across", "")
        rows.append(row(f"{arrow}: work per frame ms", "not measurable", d["work"], "p95 <= 4" if dragging else "", ok))
        rows.append(row(f"{arrow}: dropped (inside)", None, str(d["dropped"]), "0" if dragging and mon == "R1" else "",
                        d["dropped"] == 0 if dragging and mon == "R1" else None))
    if "new" in kinds and not inside and "--outside" not in sys.argv:
        rows.append(row("new: work per frame", None, "no numbers", "p95 <= 4", False))
    failed = table(rows, "median / p95 / worst (frames)")
    print(f"load average: {' '.join(str(round(x, 1)) for x in os.getloadavg())}; TOTAL {len(rows)} FAIL {failed}")
    return 1 if failed else 0


def all_of(which: str) -> int:
    kinds = ["old", "new"] if which == "both" else [which]
    out, inside = {}, {}
    for kind in kinds:
        try:
            out[kind] = outside(kind)
        except Exception:  # noqa: BLE001
            import traceback

            traceback.print_exc()
    if "new" in kinds and "--outside" not in sys.argv:
        path = os.path.join(os.environ["RIG_OUT"], "frames-inside.json")
        if os.path.exists(path):
            os.remove(path)
        extra = ["--profile"] if "--profile" in sys.argv else []
        subprocess.run([sys.executable, __file__, "--inside", *extra], timeout=90)
        if os.path.exists(path):
            with open(path) as f:
                inside = json.load(f)
    keep("frames", {"outside": out, "inside": inside})
    return judge(kinds, out, inside)


if __name__ == "__main__":
    if "--inside" in sys.argv:
        if "--profile" in sys.argv:
            import cProfile
            import pstats

            prof = cProfile.Profile()
            real_exit = os._exit

            def done(code):
                prof.disable()
                prof.dump_stats(os.path.join(os.environ["RIG_OUT"], "frames.prof"))
                st = pstats.Stats(prof, stream=sys.stdout)
                st.sort_stats("tottime").print_stats(25)
                sys.stdout.flush()
                real_exit(code)

            os._exit = done
            prof.enable()
        main()
    sys.exit(all_of(next((a for a in sys.argv[1:] if a in ("old", "new", "both")), "both")))
