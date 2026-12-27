"""The flight, looked at: slowed tenfold for pictures, at full speed for its frames. Writes f-film.png (a contact sheet).

    flock ~/.cache/claude-scratch/magpie/bench.lock timeout 80 tests/rig/shot/run.sh finish_film.py
"""
import os
import statistics
import subprocess
import time
from pathlib import Path

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from PySide6 import QtCore, QtQuick  # noqa: E402

program.lean()
p = program.Program()
OUT = Path(os.environ["RIG_OUT"])


def grab(name):
    subprocess.run(["grim", "-o", "R1", str(OUT / f"{name}.png")], check=True)
    return Image.open(OUT / f"{name}.png").convert("RGB")


def enter():
    for pressed in (True, False):
        p.snap.key(p.snap.active.index, QtCore.Qt.Key.Key_Return, "", 0, pressed, False)


def script():
    snap, finish = p.snap, p.finish
    finish.life = 60_000
    yield 1.2
    flight = snap.editor.findChild(QtQuick.QQuickItem, "flight")
    run = flight.findChild(QtCore.QObject, "flightRun")
    stills = []
    for turn, box in enumerate(((500, 300, 1400, 800), (0, 0, 2560, 1440))):
        snap.trigger("region", f"r{turn}")
        yield 0.4
        snap._chosen(0, box)
        yield 0.5
        stills.append(grab("film"))
        enter()
        run.pause()                                              # held, and set to one moment after the other
        finish._late.stop()                                      # or the stage would not wait for a flight that stands
        snap._hide.stop()
        yield 0.3
        for at in (8, 30, 55, 85, 130, 219.9):
            flight.setProperty("t", at / 220)
            yield 0.15
            stills.append(grab("film"))
        run.resume()
        yield 0.8
        stills.append(grab("film"))
        # Nothing may blink at the landing: the last moment of the flight and the preview alone are the same corner.
        diff = ImageChops.difference(stills[-2].crop((2560 - 340, 1440 - 250, 2560, 1440)), stills[-1].crop((2560 - 340, 1440 - 250, 2560, 1440)))
        worst = max(hi for _lo, hi in diff.getextrema())
        many = sum(1 for px in diff.convert("L").tobytes() if px > 24)
        print(f"box {box}: last frame against the preview alone: {many} pixels differ visibly, the most by {worst}", flush=True)
        diff.point(lambda v: min(255, v * 4)).save(OUT / f"f-blink{turn}.png")
        finish.dismiss()
        yield 0.5
    w, h = 640, 360
    sheet = Image.new("RGB", (w * 4, h * 4), "white")
    for i, still in enumerate(stills):
        cell = still.resize((w, h), Image.LANCZOS)
        ImageDraw.Draw(cell).rectangle((0, 0, w - 1, h - 1), outline=(255, 0, 255))
        sheet.paste(cell, (i % 4 * w, i // 4 * h))
    sheet.save(OUT / "f-film.png")

    # -- at full speed: when the frames of the stage came, and where the picture was in each ---------------
    finish.life = 1000
    gaps, moved = [], []
    for turn in range(5):
        snap.trigger("region", f"t{turn}")
        yield 0.4
        snap._chosen(0, (500, 300, 1400, 800))
        yield 0.5
        stage = snap.active
        stamps = []

        def note():
            if flight.property("plan") is not None:
                stamps.append((time.perf_counter(), flight.property("t")))

        stage.win.afterAnimating.connect(note)
        enter()
        yield 0.6
        stage.win.afterAnimating.disconnect(note)
        flying = [s for s, t in stamps if t < 1]
        gaps += [(b - a) * 1000 for a, b in zip(flying, flying[1:])]
        moved.append(len(flying))
        yield 1.0
    gaps.sort()
    print(f"frames per flight {moved}; between frames median {statistics.median(gaps):.1f} ms, p95 {gaps[int(len(gaps) * 0.95)]:.1f} ms, worst {gaps[-1]:.1f} ms")


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        print(flush=True)
        os._exit(0)

clock.timeout.connect(step)
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
