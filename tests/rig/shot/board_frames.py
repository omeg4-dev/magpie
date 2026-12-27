"""Work per frame while marks are drawn across a whole 2560x1440 picture with a real pointer: from `afterAnimating` (where the
textures are painted) to `afterRendering`. Run it under the bench lock."""
import math
import time

from board_common import Desk, check, move, p, run, send, typed

from desk import Frames




def stats(ms):
    s = sorted(ms)
    at = lambda q: s[min(len(s) - 1, int(len(s) * q))]  # noqa: E731
    return f"n {len(s):4d}  median {at(.5):5.2f}  p95 {at(.95):5.2f}  p99 {at(.99):5.2f}  max {s[-1]:5.2f} ms"


def script():
    desk, board = Desk("R1"), p.board
    painted = []
    flush = board.flush

    def timed():
        begin = time.perf_counter()
        flush()
        painted.append((time.perf_counter() - begin) * 1000)

    board.flush = timed
    p.snap.trigger("monitor", "1")
    yield 0.8
    win = p.snap.active.win
    frames = Frames(win)
    board._window.afterAnimating.disconnect(board._frame)        # the clock starts before the painting does
    board._window = None
    board.attach(win)
    yield from move(desk, 1200, 700)
    for name, letter, path in (("arrow", "a", lambda t: (150 + 2200 * t, 1300 - 1150 * t + 260 * math.sin(t * math.pi))),
                               ("pen", "p", lambda t: (150 + 2200 * t, 700 + 500 * math.sin(t * 7))),
                               ("loop", "o", lambda t: (1280 + 1100 * math.cos(t * 6.4), 720 + 620 * math.sin(t * 6.4))),
                               ("box", "r", lambda t: (100 + 2300 * t, 100 + 1200 * t)),
                               ("blur", "b", lambda t: (100 + 2300 * t, 100 + 1200 * t))):
        yield from typed(letter)
        send(desk.at(*path(0)), "d")
        yield 0.1
        frames.reset()
        painted.clear()
        import pointer as _p  # noqa: F401
        from board_common import pointer
        steps = 500
        lines = []
        for n in range(1, steps + 1):
            lines += [desk.at(*path(n / steps)), "s 4"]
        pointer.send(*lines)
        yield steps * 0.0045 + 0.4
        work, inside = list(frames.work), list(painted)
        pointer.wait(len(lines))
        gaps = frames.intervals()[2:len(work) - 2]                  # between frames while the hand moved
        late = sum(g > 1.5 * 1000 / 180 for g in gaps)
        print(f"{name:6s} frame work {stats(work)}\n       of it paint {stats(inside)}\n       between frames {stats(gaps)}, over 8.3 ms: {late}", flush=True)
        if name == "arrow":
            check("drawing an arrow across 2560x1440: p95 at most 4 ms", sorted(work)[int(len(work) * .95)] <= 4)
        send("u")
        yield 0.5
        board.undo()
        yield 0.2
    p.snap.cancel()
    yield 0.3


run(script)
