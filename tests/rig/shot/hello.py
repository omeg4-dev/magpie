"""Does the whole thing stand up? A region by its own doors, once saved, once cancelled. PASS or FAIL per line."""
import os
import subprocess
import sys
import time

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from PySide6 import QtCore  # noqa: E402

program.lean()
p = program.Program()
bad = []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def script():
    snap, K = p.snap, QtCore.Qt.Key
    yield 1.0
    check("idle after warming up", snap.phase == "idle" and not any(s.up for s in snap.stages), len(snap.stages), "stages")
    begin = time.perf_counter()
    snap.trigger("region", "1")
    check("choosing", snap.phase == "choose", f"{(time.perf_counter() - begin) * 1000:.0f} ms")
    snap.trigger("region", "1")
    check("the same press counts once", snap.phase == "choose")
    yield 0.5
    subprocess.run(["grim", f"{os.environ['RIG_OUT']}/hello-choose.png"])
    snap._chosen(0, (400, 300, 800, 500))
    check("editing", snap.phase == "edit")
    yield 0.4
    subprocess.run(["grim", f"{os.environ['RIG_OUT']}/hello-edit.png"])
    before = sum(len(f) for *_, f in os.walk(os.environ["RIG_SHOTS"]))
    snap.key(0, K.Key_Return, "", 0, True, False)
    snap.key(0, K.Key_Return, "", 0, False, False)
    yield 1.0
    check("idle after saving", snap.phase == "idle")
    check("one more file", sum(len(f) for *_, f in os.walk(os.environ["RIG_SHOTS"])) == before + 1)
    snap.trigger("region", "2")
    yield 0.3
    snap.key(0, K.Key_Escape, "", 0, True, False)
    snap.key(0, K.Key_Escape, "", 0, False, False)
    yield 0.4
    check("idle after Esc", snap.phase == "idle" and not any(s.up for s in snap.stages))


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        sys.stdout.flush()
        os._exit(bool(bad))


clock.timeout.connect(step)
def broken(*what):
    sys.__excepthook__(*what)
    sys.stderr.flush()
    time.sleep(0.2)                                  # Ear passes it on from a thread
    os._exit(1)


sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
