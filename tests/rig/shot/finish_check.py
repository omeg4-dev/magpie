"""Enter and what follows, in the nested Hyprland with a real pointer. PASS or FAIL per line, then the numbers.

    flock ~/.cache/claude-scratch/magpie/bench.lock timeout 120 tests/rig/shot/run.sh finish_check.py
"""
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.snap import app as program  # noqa: E402
from magpie.store import Store  # noqa: E402
from PySide6 import QtCore, QtGui, QtQuick  # noqa: E402

from pointer import Pointer  # noqa: E402

program.lean()
p = program.Program()
OUT = Path(os.environ["RIG_OUT"])
CALLS = Path(os.environ["RIG_CALLS"])
HERE = Path(__file__).resolve().parent
bad = []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def calls():
    return CALLS.read_text() if CALLS.exists() else ""


def card_rect():
    """The card in the layout's logical pixels."""
    card = p.finish.card
    g, w = card.screen.geometry(), card.win
    return (g.x() + g.width() - w.width() + w.property("card_cx"), g.y() + g.height() - w.height() + w.property("card_cy"),
            w.property("card_cw"), w.property("card_ch"))


def layers():
    said = subprocess.run(["hyprctl", "-j", "layers"], capture_output=True, text=True).stdout
    return [s["namespace"] for m in json.loads(said).values() for level in m["levels"].values() for s in level]


def corner(image, dpr):
    """The part of a grabbed monitor where the preview lies, shadow and all."""
    w, h = round(270 * dpr), round(200 * dpr)
    return image.copy(image.width() - w, image.height() - h, w, h).convertToFormat(QtGui.QImage.Format.Format_RGB32)


def enter():
    for pressed in (True, False):
        p.snap.key(p.snap.active.index, QtCore.Qt.Key.Key_Return, "", 0, pressed, False)


def pasted():
    return subprocess.run(["wl-paste", "-t", "image/png"], capture_output=True, timeout=5).stdout


def script():
    snap, finish = p.snap, p.finish
    shots = Path(os.environ["RIG_SHOTS"])
    pointer = Pointer()
    pointer.send("m 700 500")
    yield 1.2
    spent = []
    real_go = finish.go

    def timed(*a):
        begin = time.perf_counter()
        real_go(*a)
        spent.append((time.perf_counter() - begin) * 1000)

    finish.go = timed
    finish.life = 60_000

    # -- a whole monitor, ten times ---------------------------------------------------------------------
    times, clean, traces = {"clipboard": [], "file": [], "landed": [], "return": []}, None, []
    before = set(shots.rglob("*.png"))
    for n in range(10):
        snap.trigger("monitor", f"m{n}")
        yield 0.45
        grabbed = corner(snap.shots[0].image() if snap.shots[0].name == "R1" else snap.shots[1].image(), 1.25)
        if clean is None:
            clean = grabbed
        else:
            traces.append(grabbed == clean)
        begin = time.monotonic()
        enter()
        times["return"].append((time.monotonic() - begin) * 1000)
        free = snap.phase in ("leave", "idle") and not any(s.win.property("keys") for s in snap.stages)
        if n == 0:
            check("the desktop is free on return from Enter", free)
        yield 0.7
        job = finish.job
        for name in ("clipboard", "file", "landed"):
            times[name].append((job.stamps.get(name, 1e12) - begin) * 1000)
        if n == 0:
            check("the preview is there, the stage is gone", "magpie-snap-preview" in layers() and "magpie-snap" not in layers(), layers())
            check("the clipboard holds the picture", pasted() == job.png, len(job.png), "bytes")
            check("the file holds the same", job.path is not None and job.path.read_bytes() == job.png, job.path)
            image = QtGui.QImage.fromData(job.png)
            check("the picture is the whole monitor", (image.width(), image.height()) == (2560, 1440))
            store = Store(finish_config().store)
            rows = store.db.execute("select count(*) from entry").fetchone()[0]
            store.db.close()
            check("the file is in the index", rows >= 1, rows)
    check("ten files", len(set(shots.rglob("*.png")) - before) == 10)
    check("no trace of the preview in the next capture", all(traces), f"{sum(traces)}/{len(traces)}")
    check("the click sounds", calls().count("shutter.wav") >= 10)

    # -- control: the preview is visible to a capture at all -----------------------------------------------
    subprocess.run(["grim", "-o", "R1", str(OUT / "f-preview.png")], check=True)
    seen = corner(QtGui.QImage(str(OUT / "f-preview.png")), 1.25)
    check("grim sees the preview (control)", seen != clean)

    # -- time, hover, click ----------------------------------------------------------------------------
    finish.life = 1500
    snap.trigger("monitor", "h")
    yield 0.4
    enter()
    yield 0.6
    x, y, w, h = card_rect()
    pointer.send(f"m {x + w / 2} {y + h / 2}", "s 30", f"m {x + w / 2 + 3} {y + h / 2 + 2}")
    yield 2.6
    check("hovering keeps it", finish.card.up and finish.card.win.property("shown") and not finish.card.win.property("gone"))
    subprocess.run(["grim", "-o", "R1", str(OUT / "f-hover.png")], check=True)
    pointer.send("m 700 500")
    yield 2.4
    check("then its time runs out", not finish.card.up and "magpie-snap-preview" not in layers())

    finish.life = 60_000
    snap.trigger("monitor", "c")
    yield 0.4
    enter()
    yield 0.6
    x, y, w, h = card_rect()
    CALLS.write_text("")
    pointer.send(f"m {x + w / 2} {y + h / 2}", "s 80", "b")
    yield 0.9
    check("a click opens the file", f"xdg-open {finish.job.path}" in calls(), calls().strip()[-90:])
    check("and the preview leaves", not finish.card.up)

    # -- close, upload -------------------------------------------------------------------------------------
    for name, answer, word in (("upload failed", "", "Upload failed"), ("upload", "https://files.example/abc.png", "Link copied")):
        curl = Path(os.environ["MAGPIE_QUIET"]).parent / "bin" / "curl"
        curl.write_text(f'#!/bin/sh\necho "$(date +%s.%N) curl $*" >> "{CALLS}"\nsleep 0.6\nprintf "{answer}"\n')
        snap.trigger("monitor", name)
        yield 0.4
        enter()
        yield 0.6
        x, y, w, h = card_rect()
        pointer.send(f"m {x + w / 2} {y + h / 2}", "s 150", f"m {x + 20} {y + 20}", "s 250", "b")
        yield 0.85
        check(f"{name}: progress is shown", finish.card.win.property("status") == "Uploading…", finish.card.win.property("status"))
        yield 0.8
        check(f"{name}: the card says so", finish.card.win.property("status") == word, finish.card.win.property("status"))
        subprocess.run(["grim", "-o", "R1", str(OUT / f"f-{name.replace(' ', '-')}.png")], check=True)
        if answer:
            got = subprocess.run(["wl-paste", "-n"], capture_output=True, text=True, timeout=5).stdout
            check("the link is in the clipboard", got == answer, got)
        x, y, w, h = card_rect()
        pointer.send("m 700 500", "s 60", f"m {x + w / 2} {y + h / 2}", "s 150", f"m {x + w - 20} {y + 20}", "s 250", "b")
        yield 1.2
        check(f"{name}: the close button closes", not finish.card.up)
        pointer.send("m 700 500")

    # -- dragging it into another program ---------------------------------------------------------------
    drop = OUT / "f-drop.json"
    drop.unlink(missing_ok=True)
    subprocess.run(["hyprctl", "dispatch", f'hl.dsp.exec_cmd("{sys.executable} {HERE}/finish_target.py {drop}")'],
                   capture_output=True)
    client = None
    for _ in range(40):
        yield 0.1
        found = json.loads(subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True).stdout)
        client = next((c for c in found if c["title"] == "target-wayland"), None)
        if client:
            break
    check("the drop target started", client is not None)
    if client:
        yield 0.6
        snap.trigger("monitor", "d")
        yield 0.4
        enter()
        yield 0.6
        x, y, w, h = card_rect()
        sx, sy = x + w / 2, y + h / 2
        (cx, cy), (cw, ch) = client["at"], client["size"]
        tx, ty = cx + cw / 2, cy + ch / 2
        moves = [f"m {sx} {sy}", "s 100", "d", "s 60"]
        for i in range(1, 31):
            moves += [f"m {sx + (tx - sx) * i / 30} {sy + (ty - sy) * i / 30}", "s 16"]
        pointer.send(*moves, "s 300", "u", "s 100")
        for _ in range(40):
            yield 0.1
            if drop.exists() and not finish.busy():
                break
        got = json.loads(drop.read_text()) if drop.exists() else {}
        check("dropped as a picture and a file", got.get("size") == [2560, 1440] and got.get("urls") == f"file://{finish.job.path}", got)
        check("the preview got out of the way", not finish.card.up and not finish.busy())
        os.kill(client["pid"], 15)
        yield 0.3

    # -- shapes, the other monitor, a key during the flight, no motion -------------------------------------
    for name, index, box in (("wide", 0, (100, 600, 2320, 80)), ("tall", 0, (900, 100, 240, 1200)), ("tiny", 0, (600, 400, 40, 30)),
                             ("second", 1, (200, 150, 900, 600))):
        snap.trigger("region", name)
        yield 0.35
        snap._chosen(index, box)
        yield 0.35
        enter()
        yield 0.7
        out = finish.card.screen.name()
        check(f"{name}: preview on {out}", finish.card.up and out == ("R2" if index else "R1"), (finish.card.win.property("card_pw"), finish.card.win.property("card_ph")))
        subprocess.run(["grim", "-o", out, str(OUT / f"f-{name}.png")], check=True)
        finish.dismiss()
        yield 0.4

    snap.trigger("region", "q1")
    yield 0.35
    snap._chosen(0, (400, 300, 800, 500))
    yield 0.35
    frame = snap.view.property("frame")
    was = (frame.mapRectToScene(QtCore.QRectF(0, 0, frame.width(), frame.height())), frame.opacity())
    enter()
    yield 0.08
    flying = frame.mapRectToScene(QtCore.QRectF(0, 0, frame.width(), frame.height()))
    check("the frame is flying", flying != was[0], flying)
    before = len(set(shots.rglob("*.png")))
    snap.trigger("region", "q2")                     # in the middle of it
    yield 0.05
    check("a key during the flight: choosing again, preview off", snap.phase == "choose" and not finish.card.up, snap.phase, finish.card.up)
    yield 0.4
    snap._chosen(0, (400, 300, 800, 500))
    yield 0.35
    frame = snap.view.property("frame")
    now = (frame.mapRectToScene(QtCore.QRectF(0, 0, frame.width(), frame.height())), frame.opacity())
    same = max(abs(a - b) for a, b in zip((now[0].x(), now[0].y(), now[0].width(), now[0].height()), (was[0].x(), was[0].y(), was[0].width(), was[0].height())))
    check("the frame is as it was", same < 0.1 and now[1] == was[1], now)
    enter()
    yield 0.02
    enter()
    yield 0.9
    check("both pictures were written", len(set(shots.rglob("*.png"))) == before + 1 and finish.job.path is not None)

    snap.trigger("monitor:now", "n")
    yield 0.7
    check("monitor:now: preview without a flight", finish.card.up and finish.card.win.property("shown") and finish.job.path is not None)
    finish.dismiss()
    yield 0.4

    os.environ["MAGPIE_REDUCED_MOTION"] = "1"
    snap.trigger("region", "s")
    yield 0.35
    snap._chosen(0, (400, 300, 800, 500))
    yield 0.35
    frame = snap.view.property("frame")
    begin = time.monotonic()
    enter()
    still = frame.mapRectToScene(QtCore.QRectF(0, 0, frame.width(), frame.height()))
    yield 0.6
    check("without motion nothing flies", still == was[0] and finish.card.up, f"landed {(finish.job.stamps.get('landed', 0) - begin) * 1000:.0f} ms")
    del os.environ["MAGPIE_REDUCED_MOTION"]
    finish.wait()

    print("\nEnter to (ms, median / worst of 10, a whole 2560x1440 monitor)")
    for name, label in (("clipboard", "picture in the clipboard"), ("file", "file written"), ("landed", "stage gone"), ("return", "key handler returns")):
        print(f"  {label:26} {statistics.median(times[name]):6.1f} / {max(times[name]):6.1f}")
    print(f"  {'Finish.go() itself':26} {statistics.median(spent[:10]):6.1f} / {max(spent[:10]):6.1f}")
    check("clipboard within 150 ms", max(times["clipboard"]) <= 150)
    check("go() returns within 3 ms (median)", statistics.median(spent) <= 3)


def finish_config():
    from magpie.config import load

    return load()


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        print("FAILED:" if bad else "all passed", *bad, flush=True)
        os._exit(bool(bad))


def broken(*what):
    sys.__excepthook__(*what)
    sys.stderr.flush()
    time.sleep(0.2)
    os._exit(1)


sys.excepthook = broken
clock.timeout.connect(step)
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
_ = QtQuick
p.app.exec()
