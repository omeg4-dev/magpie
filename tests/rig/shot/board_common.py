"""What the board_*.py scripts share: the program inside the nested desk, a real pointer and real keys, pictures taken with grim."""
import io
import os
import subprocess
import sys
import time
from pathlib import Path

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PIL import Image, ImageChops  # noqa: E402
from PySide6 import QtCore  # noqa: E402

from pointer import Pointer  # noqa: E402

program.lean()
p = program.Program()
OUT = Path(os.environ["RIG_OUT"])
bad: list[str] = []
pointer = None
warnings: list[str] = []


def heard(kind, context, message):
    if "host portal" not in message:
        warnings.append(f"{message}")
        print("QT", message, flush=True)


QtCore.qInstallMessageHandler(heard)


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


class Desk:
    """One monitor, in its own native pixels."""

    def __init__(self, name):
        self.name = name
        self.index = next(s.index for s in p.snap.stages if s.name == name)
        self.screen = p.snap.stages[self.index].screen.geometry()
        self.dpr = 1.25 if name == "R1" else 1.0

    def at(self, x, y):
        return f"m {self.screen.x() + x / self.dpr:.2f} {self.screen.y() + y / self.dpr:.2f}"


def send(*lines):
    global pointer
    pointer = pointer or Pointer()
    pointer.send(*lines)
    pointer.wait(len(lines))


def move(desk, x, y):
    send(desk.at(x, y))
    yield 0.03


def drag(desk, points, pause=0.012):
    send(desk.at(*points[0]))
    yield 0.05
    send("d")
    yield 0.03
    for a, b in zip(points, points[1:]):
        for n in (0.5, 1):
            send(desk.at(a[0] + (b[0] - a[0]) * n, a[1] + (b[1] - a[1]) * n))
            yield pause
    send("u")
    yield 0.08


def click(desk, x, y):
    yield from drag(desk, [(x, y)])


def typed(*args):
    subprocess.run(["wtype", *args], check=True, timeout=10)
    yield 0.12


def key(name, *mods):
    held = [x for m in mods for x in ("-M", m)]
    let = [x for m in mods for x in ("-m", m)]
    yield from typed(*held, "-k", name, *let)


def grim(desk, name):
    path = OUT / name
    subprocess.run(["grim", "-o", desk.name, str(path)], check=True, timeout=10)
    return Image.open(path).convert("RGB")


def difference(seen, want, box):
    """(largest, pixels off by more than 3, where) of the part `box` of a grim picture against `want`."""
    x, y, w, h = box
    d = ImageChops.difference(seen.crop((x, y, x + w, y + h)), want.convert("RGB"))
    return max(b for _a, b in d.getextrema()), sum(d.convert("L").histogram()[4:]), d.getbbox()


def the_file(items=None):
    board = p.board
    return Image.open(io.BytesIO(board.renderer.export_png(board.items() if items is None else items))).convert("RGB")


def shots():
    return sorted(Path(os.environ["RIG_SHOTS"]).rglob("*.png"), key=lambda f: f.stat().st_mtime)


def run(script):
    steps, clock = script(), QtCore.QTimer(singleShot=True)

    def step():
        try:
            clock.start(round(next(steps) * 1000))
        except StopIteration:
            print("failed:", bad or "nothing", "| Qt messages:", len(warnings), flush=True)
            os._exit(bool(bad))

    def broken(*what):
        sys.__excepthook__(*what)
        sys.stderr.flush()
        time.sleep(0.2)
        os._exit(1)

    clock.timeout.connect(step)
    sys.excepthook = broken
    QtCore.QTimer.singleShot(0, p.snap.warm)
    QtCore.QTimer.singleShot(900, step)
    p.app.exec()
