"""Rough treatment: hammered keys, Esc at every moment, a new press into everything, monitors that leave, and a process that is dead,
stuck or broken. After each one: idle, no surface of ours, the keyboard back where it was. PASS or FAIL per line.

    tests/rig/shot/run.sh rough_check.py [presses|escape|again|monitors|fail|client|oldtool|recovery ...]
"""
import errno
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ["MAGPIE_SHOT"] = "qml"
from magpie.shot import upscale  # noqa: E402
from magpie.snap import app as program  # noqa: E402
from magpie.snap import capture, client  # noqa: E402
from PySide6 import QtCore  # noqa: E402

WHAT = sys.argv[1:] or ["presses", "escape", "again", "monitors", "fail", "client", "oldtool", "recovery"]
SIG, OUT = os.environ["HYPRLAND_INSTANCE_SIGNATURE"], os.environ["RIG_OUT"]
TYPED = f"{OUT}/rough-typed"
RECEIVER = """
import sys
from PySide6 import QtWidgets
app = QtWidgets.QApplication(["rough-receiver"])
w = QtWidgets.QLineEdit(); w.setWindowTitle("rough receiver")
w.textChanged.connect(lambda t: open(sys.argv[1], "w").write(t))
w.show(); w.setFocus(); app.exec()
"""

program.lean()
p = program.Program()
p.answer_the_door()
bad, passed, serial = [], [], [100]


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    (passed if ok else bad).append(name)


def hypr(*words):
    return subprocess.run(["hyprctl", "-i", SIG, *words], capture_output=True, text=True, timeout=5).stdout


def ours():
    found = []
    for monitor in json.loads(hypr("-j", "layers")).values():
        for level in monitor["levels"].values():
            found += [x["namespace"] for x in level if x["namespace"] == "magpie-snap"]
    return found


def mapped():
    return any(s.up for s in p.snap.stages) or bool(ours())


def focus():
    return json.loads(hypr("-j", "activewindow") or "{}").get("title")


def focus_receiver():
    hypr("dispatch", 'hl.dsp.focus({ window = "title:rough receiver" })')


def on_receiver(fx, fy):
    """A point of the receiver window, logical. A pointer left anywhere else gives that window the keyboard (follow_mouse)."""
    w = next(c for c in json.loads(hypr("-j", "clients")) if c["title"] == "rough receiver")
    return round(w["at"][0] + w["size"][0] * fx), round(w["at"][1] + w["size"][1] * fy)


def move(fx, fy):
    return "m {} {}".format(*on_receiver(fx, fy))


def number():
    serial[0] += 1
    return str(serial[0])


def event(press, mode="region"):
    hypr("dispatch", f'hl.dsp.event("magpie-shot,{press},{mode}")')


def bus(press, mode="region", dest=None):
    return subprocess.Popen(["gdbus", "call", "--session", "--dest", dest or client.bus_name(), "--object-path", client.PATH,
                             "--method", f"{client.NAME}.Shoot", mode, press], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def keys(*words):
    return subprocess.Popen(["wtype", *words])


def wait_child(child):
    while child.poll() is None:
        yield 0.01
    return child


def state(dest=None):
    """What the process says of itself, asked over the bus as anyone else would."""
    child = subprocess.Popen(["gdbus", "call", "--session", "--dest", dest or client.bus_name(), "--object-path", client.PATH,
                              "--method", f"{client.NAME}.State"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    yield from wait_child(child)
    out = child.stdout.read().strip()
    return json.loads(out[2:-3]) if out.startswith("('") else {}


def clean_state(name, before):
    said = yield from state()
    typed = open(TYPED).read() if os.path.exists(TYPED) else ""
    keys("z")
    yield 0.25
    now = open(TYPED).read() if os.path.exists(TYPED) else ""
    check(name, said.get("phase") == "idle" and said.get("events") and said.get("pid") == os.getpid() and not mapped()
          and focus() == before and now == typed + "z",
          f"phase={p.snap.phase} layers={ours()} focus={focus()!r} typed={now == typed + 'z'}")


def escape():
    keys("-k", "Escape")
    yield 0.35


def to_edit(box=(400, 300, 800, 500)):
    p.snap.trigger("region", number())
    yield 0.25
    p.snap._chosen(0, box)
    yield 0.35


def pngs(folder=None):
    return {os.path.join(d, f) for d, _, files in os.walk(folder or os.environ["RIG_SHOTS"]) for f in files if f.endswith(".png")}


def until(true, seconds=6.0):
    end = time.monotonic() + seconds
    while not true() and time.monotonic() < end:
        yield 0.05


def next_press(after):
    """The key, as the desktop sends it, a region, Enter: one more file."""
    before = pngs()
    event(number())
    yield from until(lambda: p.snap.phase == "choose", 2)
    p.snap._chosen(0, (400, 300, 800, 500))
    yield 0.3
    keys("-k", "Return")
    yield from until(lambda: p.snap.phase == "idle" and not p.finish.busy() and len(pngs() - before) == 1)
    check(f"  the next press after {after} gives a screenshot", p.snap.phase == "idle" and len(pngs() - before) == 1,
          p.snap.phase, len(pngs() - before))
    p.finish.hide_now()
    yield 0.15


def presses():
    said = yield from state()
    good = said.get("phase") == "idle" and said.get("warm") and said.get("monitors") == [x.name for x in p.snap.stages]
    check("State: idle, warm, its monitors, and no key press", good and said.get("capture") in ("quick", "grim") and not mapped(), said)
    before = focus()
    stages = len(p.snap.stages)
    seen, children = [], []
    p.snap.said.connect(seen.append)
    max_up = [0]

    def track(_phase):
        max_up[0] = max(max_up[0], sum(1 for s in p.snap.stages if s.up))

    p.snap.said.connect(track)
    for n in range(10):
        press = number()
        event(press) if n % 3 else children.append(bus(press))
        if n % 2:
            children.append(bus(press))              # the same number, the other way
        yield 0.045
    yield 0.8
    for c in children:
        yield from wait_child(c)
    check("ten presses: at most one stage a monitor", len(ours()) <= stages and max_up[0] <= stages, ours(), max_up[0])
    check("ten presses: each number once", seen.count("grab") + seen.count("leave") == 10, seen.count("grab"), seen.count("leave"))
    if p.snap.phase != "idle":
        yield from escape()
    yield from clean_state("ten presses: clean after", before)

    press = number()
    event(press)
    yield from wait_child(bus(press))
    yield 0.5
    check("one number, both ways (event first): choosing", p.snap.phase == "choose", p.snap.phase)
    yield from escape()
    yield from clean_state("the next press works and ends", before)

    press = number()
    yield from wait_child(bus(press))
    event(press)
    yield 0.5
    check("one number, both ways (gdbus first): choosing", p.snap.phase == "choose", p.snap.phase)
    yield from escape()
    yield from clean_state("gdbus-first deduplication clean", before)


def esc_at():
    focus_receiver()
    yield 0.25
    before = focus()
    for label, wait in (("first frame", 0.025), ("dim fade", 0.06), ("resting", 0.25)):
        focus_receiver()
        yield 0.1
        event(number())
        deadline = time.time() + 1
        while p.snap.phase == "idle" and time.time() < deadline:
            yield 0.005
        yield wait
        yield from escape()
        yield from clean_state(f"Esc while choosing ({label})", before)

    # Esc in the middle of the window spring in choose.
    focus_receiver()
    yield 0.1
    p.snap.trigger("region", number())
    yield 0.25
    pointer.send(move(0.2, 0.2))
    pointer.wait(1)
    yield 0.05
    pointer.send(move(0.8, 0.8))
    pointer.wait(1)
    yield 0.04
    yield from escape()
    yield from clean_state("Esc in the middle of a spring", before)

    # Esc in the middle of a drag in choose.
    focus_receiver()
    yield 0.1
    p.snap.trigger("region", number())
    yield 0.3
    pointer.send(move(0.1, 0.1), "d", move(0.8, 0.6))
    pointer.wait(3)
    yield 0.06
    yield from escape()
    pointer.send("u")
    pointer.wait(1)
    yield 0.1
    yield from clean_state("Esc in the middle of a drag", before)

    for label, wait in (("tools slide", 0.04), ("editor lift", 0.09), ("resting", 0.4)):
        focus_receiver()
        yield 0.1
        p.snap.trigger("region", number())
        yield 0.2
        p.snap._chosen(0, (400, 300, 800, 500))
        yield wait
        yield from escape()
        yield from clean_state(f"Esc while editing ({label})", before)

    # Esc in the middle of drawing on the board.
    focus_receiver()
    yield 0.1
    x, y = on_receiver(0, 0)                          # a cut-out that lies over the receiver, for the same reason
    yield from to_edit((round(x * 1.25), round(y * 1.25), 600, 500))
    keys("r")
    yield 0.1
    pointer.send(move(0.2, 0.2), "d", move(0.6, 0.5))
    pointer.wait(3)
    yield 0.05
    yield from escape()
    pointer.send("u")
    pointer.wait(1)
    yield 0.1
    yield from clean_state("Esc while drawing in editor", before)

    # Esc during the flight: keyboard focus must already be back on `before`, and flight must finish cleanly.
    focus_receiver()
    yield 0.1
    yield from to_edit()
    keys("-k", "Return")
    yield 0.05
    keys("-k", "Escape")
    yield 0.05
    typed_during = open(TYPED).read() if os.path.exists(TYPED) else ""
    keys("q")
    yield 0.45
    now_during = open(TYPED).read() if os.path.exists(TYPED) else ""
    said = yield from state()
    check("Esc during the flight", said.get("phase") == "idle" and not mapped() and focus() == before and now_during == typed_during + "q",
          f"phase={p.snap.phase} layers={ours()} focus={focus()!r} typed={now_during == typed_during + 'q'}")


def again():
    def now():
        p.snap.trigger("region", number())

    fake = f"{OUT}/rough-fake-esrgan"
    open(fake, "w").write(
        "#!/usr/bin/env python3\nimport sys, time\nfrom PIL import Image\n"
        "a = dict(zip(sys.argv[1::2], sys.argv[2::2]))\n"
        "for p in (15, 55): print(f'{p}.00%', file=sys.stderr, flush=True); time.sleep(0.45)\n"
        "im = Image.open(a['-i']); im.resize((im.width * 2, im.height * 2)).save(a['-o'])\n"
    )
    os.chmod(fake, 0o755)
    real_bin, real_avail = upscale.binary, p.tools._available
    upscale.binary = lambda: fake
    p.tools._available = True
    try:
        for what, prepare in (("choosing", None), ("dragging", "drag"), ("editing", ""), ("typing text", "t"),
                              ("emoji picker", "e"), ("upscaling", "up")):
            if prepare in (None, "drag"):
                now()
                yield 0.3
                if prepare:
                    pointer.send("m 400 300", "d", "m 700 500")
            else:
                yield from to_edit()
                if prepare == "t":
                    keys("t")
                    yield 0.2
                    pointer.send("m 500 400", "b")
                    yield 0.2
                    keys("hello")
                elif prepare == "e":
                    keys("e")
                elif prepare == "up":
                    p.board.asked.emit("upscale2")
            yield 0.2
            if prepare == "up":
                check("  upscaling is busy before second press", p.tools.upState == "busy", p.tools.upState)
            was = p.snap.phase
            now()
            yield 0.3
            expect = "idle" if was == "choose" else "edit"
            check(f"press while {what}", p.snap.phase == expect, f"{was} -> {p.snap.phase}")
            pointer.send("u")
            for _ in range(3):
                if p.snap.phase != "idle":
                    yield from escape()
            check(f"  and Esc ends it ({what})", p.snap.phase == "idle" and not mapped(), p.snap.phase)
    finally:
        upscale.binary = real_bin
        p.tools._available = real_avail

    for what, wait in (("the flight runs", 0.05), ("the preview is up", 0.9)):
        p.finish.hide_now()
        yield 0.1
        clean_shots = p.snap.source.grab()
        clean = [bytes(s.cut((0, 0, s.pw, s.ph)).get_data()) for s in clean_shots]
        yield from to_edit()
        keys("-k", "Return")
        yield wait
        now()
        yield 0.3
        got = [bytes(s.shot.cut((0, 0, s.shot.pw, s.shot.ph)).get_data()) if s.shot else b"" for s in p.snap.stages]
        differ = sum(
            sum(a != b for a, b in zip(memoryview(g).cast("I"), memoryview(c).cast("I"))) if g != c else 0
            for g, c in zip(got, clean)
        )
        same_len = len(got) == len(clean) and all(len(g) == len(c) for g, c in zip(got, clean))
        check(f"press while {what}: nothing of ours in the picture", same_len and differ == 0, f"{differ} pixels differ")
        yield from escape()
        p.finish.hide_now()
        yield 0.2


def monitors():
    for phase in ("grab", "choose", "edit", "edit on R2", "leave"):
        p.snap.trigger("region", number())
        if phase != "grab":
            yield 0.3
        if phase.startswith("edit") or phase == "leave":
            index = next(s.index for s in p.snap.stages if s.name == ("R2" if "R2" in phase else "R1"))
            p.snap._chosen(index, (100, 100, 600, 400))
            yield 0.3
        if phase == "leave":
            keys("-k", "Return")
            yield 0.03
        hypr("output", "remove", "R2")
        yield 0.8
        check(f"R2 leaves in {phase}: idle, one stage", p.snap.phase == "idle" and not mapped() and len(p.snap.stages) == 1,
              p.snap.phase, len(p.snap.stages), ours())
        p.snap.trigger("region", number())
        yield 0.4
        check("  a press works without it", p.snap.phase == "choose", p.snap.phase)
        yield from escape()
        hypr("output", "create", "headless", "R2")
        yield 1.2
        p.snap.trigger("region", number())
        yield 0.4
        check("  and with it back", p.snap.phase == "choose" and len(ours()) == 2, p.snap.phase, ours())
        yield from escape()
    for scale in (1.6, 1.25):
        hypr("eval", f'hl.monitor({{ output = "R1", mode = "2560x1440", position = "0x0", scale = {scale} }})')
        yield 1.2
        p.snap.trigger("region", number())
        yield 0.4
        s = next(s for s in p.snap.stages if s.name == "R1")
        check(f"R1 at scale {scale}: the surface fits", s.shot is not None and abs(s.dpr - scale) < 0.01 and s.win.width() == round(2560 / scale),
              round(s.dpr, 3), s.win.width())
        yield from escape()


def fail():
    calls = os.environ["RIG_CALLS"]

    def said():
        return open(calls).read().count("notify-send") if os.path.exists(calls) else 0

    def boom():
        raise OSError("planted")

    for what, obj, name, fake, act in (("capture fails", p.snap.source, "grab", boom, "press"),
                                       ("the editor fails to open", p.board, "open", lambda *a, **k: boom(), "choose"),
                                       ("saving fails", p.finish, "go", lambda *a: boom(), "save")):
        real, count = getattr(obj, name), said()
        setattr(obj, name, fake)
        p.snap.trigger("region", number())
        yield 0.3
        if act != "press":
            p.snap._chosen(0, (400, 300, 800, 500))
            yield 0.3
        if act == "save":
            p.snap.save()
        yield 0.3
        setattr(obj, name, real)
        check(f"{what}: idle, nothing left, one notification", p.snap.phase == "idle" and not mapped() and said() == count + 1,
              p.snap.phase, ours(), said() - count)
        yield from next_press(what)

    lib, p.snap.source.lib = p.snap.source.lib, None
    shots = p.snap.source.grab()
    check("without the library grim gives both monitors", len(shots) == 2)

    path, cache = os.environ["PATH"], os.environ["XDG_CACHE_HOME"]
    os.environ["PATH"] = os.path.dirname(calls) + "/bin"
    count = said()
    try:
        p.snap.trigger("region", number())
        yield 0.3
    finally:
        os.environ["PATH"], p.snap.source.lib = path, lib
    check("without library and grim: idle, nothing left, one notification, no hang",
          p.snap.phase == "idle" and not mapped() and said() == count + 1, p.snap.phase, ours(), said() - count)
    yield from next_press("capture without library and grim")

    os.environ["CC"] = "/nonexistent"
    os.environ["XDG_CACHE_HOME"] = f"{OUT}/rough-nocc-{time.time_ns()}"
    try:
        other = capture.Source()
        begin = time.perf_counter()
        got = other.grab()
        check("no compiler / capture.so missing: grim", other.lib is None and len(got) == 2, f"{(time.perf_counter() - begin) * 1000:.0f} ms")
        real_source = p.snap.source
        p.snap.source = other
        p.snap.trigger("region", number())
        yield 0.4
        check("no compiler: trigger still opens choose", p.snap.phase == "choose", p.snap.phase)
        yield from escape()
        p.snap.source = real_source
    finally:
        os.environ["XDG_CACHE_HOME"] = cache
        os.environ.pop("CC", None)

    # Compositor stuck: quick capture and hyprland queries must time out quickly without hanging.
    rig_pid = int(Path(os.environ["RIG_OUT"]).parent.joinpath("pid").read_text().strip())

    def wake_later(delay):
        time.sleep(delay)
        os.kill(rig_pid, signal.SIGCONT)

    # Test with no grim available so stuck compositor does not block on grim fallback.
    os.environ["PATH"] = os.path.dirname(calls) + "/bin"
    count = said()
    t0 = time.perf_counter()
    os.kill(rig_pid, signal.SIGSTOP)
    resumer = threading.Thread(target=wake_later, args=(1.2,), daemon=True)
    resumer.start()
    try:
        p.snap.trigger("region", number())
    finally:
        resumer.join(timeout=3)
        os.kill(rig_pid, signal.SIGCONT)
        os.environ["PATH"] = path
    took = time.perf_counter() - t0
    yield 0.2
    check("stuck compositor: error notification, idle, no hang", p.snap.phase == "idle" and not mapped() and said() == count + 1 and took < 2.5,
          f"{took:.2f}s", p.snap.phase)
    # After compositor resumes, next shot works.
    p.snap.trigger("region", number())
    yield 0.4
    check("after stuck compositor: next press works", p.snap.phase == "choose", p.snap.phase)
    yield from escape()

    def finish_delivery():
        deadline = time.monotonic() + 4.0
        while (p.snap.phase != "idle" or p.finish.busy()) and time.monotonic() < deadline:
            yield 0.05
        yield 0.15

    # Delivery failures: folder not writable, disk full, clipboard tool missing.
    shots_dir = Path(os.environ["RIG_SHOTS"])
    shots_dir.mkdir(parents=True, exist_ok=True)
    # 1) Folder not writable
    yield from to_edit()
    subprocess.run(["wl-copy", "--clear"], timeout=5)
    locked = [shots_dir, *[d for d in shots_dir.rglob("*") if d.is_dir()]]
    for d in locked:
        d.chmod(0o555)
    count = said()
    try:
        p.snap.save()
        yield from finish_delivery()
    finally:
        for d in reversed(locked):
            d.chmod(0o755)
    clip = subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=5)
    check("folder not writable: error notification, idle, picture in clipboard",
          p.snap.phase == "idle" and said() == count + 1 and clip.returncode == 0 and clip.stdout.startswith(b"\x89PNG"),
          p.snap.phase, said() - count, len(clip.stdout))
    p.finish.hide_now()
    yield from next_press("a folder that cannot be written")

    # The target folder is not there at all: the drive is not mounted.
    config = Path(os.environ["MAGPIE_CONFIG"])
    normal, spare = config.read_text(), f"{OUT}/rough-fallback-{time.time_ns()}"
    lines = [x for x in normal.splitlines() if not x.startswith(("shots_root", "shots_fallback"))]
    config.write_text("\n".join([*lines, 'shots_root = "/nonexistent-drive/shots"', f'shots_fallback = "{spare}"', ""]))
    try:
        yield from to_edit()
        subprocess.run(["wl-copy", "--clear"], timeout=5)
        count = said()
        p.snap.save()
        yield from finish_delivery()
        yield 0.3
        clip = subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=5)
        check("target drive not mounted: saved in the fallback folder, said once, picture in clipboard",
              p.snap.phase == "idle" and len(pngs(spare)) == 1 and said() == count + 1 and clip.stdout.startswith(b"\x89PNG")
              and not Path("/nonexistent-drive").exists(), p.snap.phase, len(pngs(spare)), said() - count, len(clip.stdout))
    finally:
        config.write_text(normal)
    p.finish.hide_now()
    yield from next_press("a drive that was not there")

    # 2) Disk full (planted os.replace raising ENOSPC)
    yield from to_edit()
    subprocess.run(["wl-copy", "--clear"], timeout=5)
    real_replace = os.replace

    def disk_full(src, dst):
        raise OSError(errno.ENOSPC, "No space left on device")

    os.replace = disk_full
    count = said()
    try:
        p.snap.save()
        yield from finish_delivery()
    finally:
        os.replace = real_replace
    clip = subprocess.run(["wl-paste", "--type", "image/png"], capture_output=True, timeout=5)
    check("disk full: error notification, idle, picture in clipboard",
          p.snap.phase == "idle" and said() == count + 1 and clip.returncode == 0 and clip.stdout.startswith(b"\x89PNG"),
          p.snap.phase, said() - count, len(clip.stdout))
    p.finish.hide_now()
    yield from next_press("a full disk")

    # 3) Clipboard tool missing (wl-copy removed from PATH)
    noclip_bin = Path(f"{OUT}/rough-noclip-bin")
    shutil.rmtree(noclip_bin, ignore_errors=True)
    noclip_bin.mkdir(parents=True)
    for d in path.split(":"):
        dp = Path(d)
        if not dp.is_dir():
            continue
        for item in dp.iterdir():
            if item.name == "wl-copy":
                continue
            dst = noclip_bin / item.name
            if not dst.exists():
                try:
                    dst.symlink_to(item)
                except OSError:
                    pass
    before_files = sum(len(f) for *_, f in os.walk(shots_dir))
    yield from to_edit()
    os.environ["PATH"] = str(noclip_bin)
    count = said()
    try:
        p.snap.save()
        yield from finish_delivery()
    finally:
        os.environ["PATH"] = path
        shutil.rmtree(noclip_bin, ignore_errors=True)
    after_files = sum(len(f) for *_, f in os.walk(shots_dir))
    check("clipboard tool missing: error notification, idle, picture saved to disk",
          p.snap.phase == "idle" and said() == count + 1 and after_files == before_files + 1,
          p.snap.phase, said() - count, after_files - before_files)
    p.finish.hide_now()
    yield from next_press("a missing clipboard tool")


def waited(spawn_env=None):
    """One call of the client in its own process: (answered, seconds)."""
    code = ("import time; from magpie.snap import client; b = time.monotonic(); "
            "ok = client.shoot('region', '" + number() + "'); print(int(ok), time.monotonic() - b)")
    return subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True, env={**os.environ, **(spawn_env or {})})


def clients():
    """The service is a process of its own here. `systemctl` is the rig's fake, so the client is given one that starts it."""
    fake = os.path.join(os.path.dirname(os.environ["RIG_CALLS"]), "bin", "systemctl")
    pidfile, old = f"{OUT}/rough-pids", open(fake).read()
    name = "dev.omega.MagpieShotRough"
    env = {"MAGPIE_SHOT_BUS": name}
    start = f"#!/bin/sh\n{sys.executable} -m magpie snap >{OUT}/rough-service.log 2>&1 </dev/null &\necho $! >> {pidfile}\n"
    open(pidfile, "w").close()

    def run(label, script, limit, want=True, extra=None):
        open(fake, "w").write(script)
        child = waited({**env, **(extra or {})})
        while child.poll() is None:
            yield 0.05
        ok, seconds = child.stdout.read().split()
        check(f"client: {label}", bool(int(ok)) is want and float(seconds) < limit, f"answered={ok} after {float(seconds):.2f} s")
        if want:                                     # then the screen is frozen for choosing; the same key again closes it
            said = {}
            for _ in range(20):
                said = yield from state(name)
                if said.get("phase") == "choose":
                    break
                yield 0.05
            check(f"  and the screenshot is up ({label})", said.get("phase") == "choose", said.get("phase"))
            yield from wait_child(bus(number(), dest=name))
            yield 0.3

    def pids():
        return [int(x) for x in open(pidfile).read().split()]

    def end():
        for pid in pids():
            try:
                os.kill(pid, signal.SIGCONT)
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        open(pidfile, "w").close()

    try:
        yield from run("not started", start, 1.2)
        yield from run("running", start, 0.5)
        end()
        yield 0.2
        yield from run("killed", start, 1.2)
        os.kill(pids()[-1], signal.SIGSTOP)
        yield from run("stopped (SIGSTOP): ended and started anew", start, 2.0)
        end()
        yield 0.2
        broken = f"{OUT}/rough-broken"
        os.makedirs(f"{broken}/shiboken6", exist_ok=True)
        open(f"{broken}/shiboken6/__init__.py", "w").write("raise ImportError('planted')\n")
        crash = f"#!/bin/sh\nPYTHONPATH={broken}:$PYTHONPATH {sys.executable} -m magpie snap >/dev/null 2>&1 &\nexit 0\n"
        yield from run("crashes at start-up: the old tool within 2 s", crash, 2.0, want=False)
        yield from run("no unit, process crashes: the old tool at once", "#!/bin/sh\nexit 5\n", 1.0, want=False,
                       extra={"PYTHONPATH": f"{broken}:{os.environ['PYTHONPATH']}"})

    finally:
        end()
        open(fake, "w").write(old)


#: `magpie shot region` as a key binding runs it. One thing is bent: the old tool's flag for the clipboard notifier, which
#: would otherwise be the real desktop's.
AS_BOUND = """
import os, runpy, sys
from pathlib import Path
from magpie.shot import output
output.IGNORE_FLAG = Path(os.environ["MAGPIE_QUIET"])
sys.argv = ["magpie", "shot", "region"]
runpy.run_module("magpie", run_name="__main__", alter_sys=True)
"""


def layers():
    return {x["namespace"] for m in json.loads(hypr("-j", "layers")).values() for lv in m["levels"].values() for x in lv}


def old_saves(label, env, limit):
    """The real old tool (`shot/`, GTK) from the key to a PNG on the disk: Enter takes the screen, Enter saves it."""
    from magpie import preload
    from PIL import Image

    env = {**{k: v for k, v in env.items() if k != "MAGPIE_SHOT"}, "LD_PRELOAD": preload.find_library(), preload.MARKER: "1"}
    log = open(f"{OUT}/rough-old.log", "w")
    pointer.send("m 700 300")                        # the old tool takes, and gives the keyboard to, the monitor under the pointer
    pointer.wait(1)
    before, begin = pngs(), time.monotonic()
    cli = subprocess.Popen([sys.executable, "-c", AS_BOUND], env=env, stdout=log, stderr=log)
    try:
        yield from until(lambda: "magpie-shot" in layers() or cli.poll() is not None)
        took = time.monotonic() - begin
        check(f"old tool, {label}: its own surface is up, none of the new", "magpie-shot" in layers() and "magpie-snap" not in layers()
              and took < limit, f"after {took:.2f} s", sorted(layers()))
        yield 0.8
        pointer.send("m 710 310")                    # a motion it sees: Enter takes the monitor under the pointer
        pointer.wait(1)
        yield 0.2
        keys("-k", "Return")
        yield 1.5
        pointer.send("m 720 320")                    # a hand moves: the editor, new on the screen, has the pointer and the keys
        pointer.wait(1)
        yield 0.2
        keys("-k", "Return")
        yield from until(lambda: pngs() - before)
        if not pngs() - before:
            subprocess.run(["grim", f"{OUT}/rough-old-stuck.png"])
        new = sorted(pngs() - before)
        size = Image.open(new[0]).size if new else None
        check(f"old tool, {label}: it saved the picture", len(new) == 1 and size in ((2560, 1440), (1920, 1080)), size, new[:1])
    finally:
        cli.terminate()
        try:
            cli.wait(timeout=3)
        except subprocess.TimeoutExpired:
            cli.kill()
            cli.wait()
        log.close()
    yield 0.5


def oldtool():
    fake = os.path.join(os.path.dirname(os.environ["RIG_CALLS"]), "bin", "systemctl")
    old = open(fake).read()
    config = Path(os.environ["MAGPIE_CONFIG"])
    normal = config.read_text()
    broken = f"{OUT}/rough-broken"
    os.makedirs(f"{broken}/shiboken6", exist_ok=True)
    open(f"{broken}/shiboken6/__init__.py", "w").write("raise ImportError('planted')\n")
    try:
        open(fake, "w").write("#!/bin/sh\nexit 5\n")
        yield from old_saves("the new process cannot start",
                             {**os.environ, "MAGPIE_SHOT_BUS": "dev.omega.MagpieShotRough", "PYTHONPATH": f"{broken}:{os.environ['PYTHONPATH']}"}, 3.0)
        # The config asks for it. The new one is running here and must not be asked.
        config.write_text(normal.replace('shot = "qml"', 'shot = "gtk"'))
        check("the config says gtk", 'shot = "gtk"' in config.read_text())
        yield from old_saves('shot = "gtk" in the config', dict(os.environ), 3.0)
        check("  and the new tool was not asked", p.snap.phase == "idle" and not mapped(), p.snap.phase)
    finally:
        config.write_text(normal)
        open(fake, "w").write(old)
    yield from next_press("the old tool")


def recovery():
    # Requirement 8a: missing EGL driver -> software fallback, next press works.
    bus_a = "dev.omega.MagpieShotLossA"
    proc_a = subprocess.Popen([sys.executable, "-m", "magpie", "snap"],
                              env={**os.environ, "MAGPIE_SHOT_BUS": bus_a, "__EGL_VENDOR_LIBRARY_FILENAMES": "/nonexistent.json"},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        said = {}
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            said = yield from state(bus_a)
            if said.get("warm"):
                break
            yield 0.1
        bus(number(), dest=bus_a).wait(timeout=5)
        yield 0.4
        after = yield from state(bus_a)
        bus(number(), dest=bus_a).wait(timeout=5)
        yield 0.3
        check("lost context (no EGL): software fallback and press works",
              said.get("phase") == "idle" and said.get("warm") and after.get("phase") == "choose", said, after)
    finally:
        proc_a.terminate()
        proc_a.wait(timeout=3)

    # Requirement 8b: EGL context destroyed mid-shot -> restarts in software with shot, next press works.
    bus_b = "dev.omega.MagpieShotLossB"
    wrapper = (
        "import ctypes, os, sys\n"
        "from PySide6 import QtCore\n"
        "from magpie.snap import app\n"
        "from magpie.snap.conductor import Conductor\n"
        "orig = Conductor._start\n"
        "def wrapped(self, mode, now):\n"
        "    orig(self, mode, now)\n"
        "    if os.environ.get('MAGPIE_SOFTWARE') != '1':\n"
        "        def destroy():\n"
        "            if getattr(destroy, 'done', False): return\n"
        "            destroy.done = True\n"
        "            egl = ctypes.CDLL('libEGL.so.1')\n"
        "            for n in ('eglGetCurrentDisplay', 'eglGetCurrentContext'):\n"
        "                getattr(egl, n).restype = ctypes.c_void_p\n"
        "            d, c = egl.eglGetCurrentDisplay(), egl.eglGetCurrentContext()\n"
        "            egl.eglMakeCurrent(ctypes.c_void_p(d), None, None, None)\n"
        "            egl.eglDestroyContext(ctypes.c_void_p(d), ctypes.c_void_p(c))\n"
        "        self.stages[0].win.afterFrameEnd.connect(destroy, QtCore.Qt.ConnectionType.DirectConnection)\n"
        "Conductor._start = wrapped\n"
        "sys.exit(app.main([]))\n"
    )
    proc_b = subprocess.Popen([sys.executable, "-c", wrapper],
                              env={**os.environ, "MAGPIE_SHOT_BUS": bus_b},
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            s = yield from state(bus_b)
            if s.get("warm"):
                break
            yield 0.1
        bus(number(), dest=bus_b).wait(timeout=5)
        yield 1.8
        recovered = yield from state(bus_b)
        bus(number(), dest=bus_b).wait(timeout=5)  # close choose
        yield 0.4
        bus(number(), dest=bus_b).wait(timeout=5)  # next press works
        yield 0.4
        next_up = yield from state(bus_b)
        bus(number(), dest=bus_b).wait(timeout=5)
        yield 0.3
        check("lost context (eglDestroyContext): restarted in software, next press works",
              recovered.get("phase") == "choose" and next_up.get("phase") == "choose", recovered, next_up)
    finally:
        proc_b.terminate()
        proc_b.wait(timeout=3)

    # Requirement 9: Hyprland socket2 goes away and comes back with a new instance signature.
    bus_c = "dev.omega.MagpieShotSock2"
    rt = Path(tempfile.mkdtemp(prefix="rough-rt-"))
    real_hypr = Path(os.environ["XDG_RUNTIME_DIR"]) / "hypr" / SIG
    display = os.path.basename(os.environ["WAYLAND_DISPLAY"])
    servers, conns = [], []

    def serve(sig_name):
        d = rt / "hypr" / sig_name
        d.mkdir(parents=True, exist_ok=True)
        (d / "hyprland.lock").write_text(f"{os.getpid()}\n{display}\n")
        (d / ".socket.sock").symlink_to(real_hypr / ".socket.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(str(d / ".socket2.sock"))
        srv.listen(4)
        srv.settimeout(0.2)
        servers.append(srv)
        ready = threading.Event()

        def accept_loop():
            while srv.fileno() >= 0:
                try:
                    c, _ = srv.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                conns.append(c)
                ready.set()

        threading.Thread(target=accept_loop, daemon=True).start()
        return d, srv, ready

    sig1 = "rough_sig_1"
    d1, srv1, rdy1 = serve(sig1)
    proc_c = subprocess.Popen(
        [sys.executable, "-m", "magpie", "snap"],
        env={**os.environ, "MAGPIE_SHOT_BUS": bus_c, "XDG_RUNTIME_DIR": str(rt), "HYPRLAND_INSTANCE_SIGNATURE": sig1},
        stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
    )
    try:
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline:
            s1 = yield from state(bus_c)
            if rdy1.is_set() and s1.get("warm") and s1.get("events"):
                break
            yield 0.05
        # Drop socket2 while Hyprland's command socket (.socket.sock) is still alive.
        for c in list(conns):
            c.close()
        conns.clear()
        srv1.close()
        (d1 / ".socket2.sock").unlink(missing_ok=True)
        yield 0.2
        s_down = yield from state(bus_c)
        # While socket2 is gone, gdbus Shoot still works.
        yield from wait_child(bus(number(), dest=bus_c))
        yield 0.4
        s_dbus = yield from state(bus_c)
        yield from wait_child(bus(number(), dest=bus_c))
        yield 0.3
        # Old signature goes away, new instance signature comes up.
        shutil.rmtree(d1, ignore_errors=True)
        sig2 = "rough_sig_2"
        d2, srv2, rdy2 = serve(sig2)
        deadline = time.monotonic() + 2.5
        while time.monotonic() < deadline and not rdy2.is_set():
            yield 0.05
        yield 0.1
        s_up = yield from state(bus_c)
        if conns:
            conns[-1].sendall(f"custom>>magpie-shot,{number()},region\n".encode())
        yield 0.4
        s_ev = yield from state(bus_c)
        yield from wait_child(bus(number(), dest=bus_c))
        yield 0.3
        check("socket2 gone and new signature back: gdbus works meanwhile, events reconnect",
              s1.get("events") and not s_down.get("events") and s_dbus.get("phase") == "choose"
              and s_up.get("events") and s_ev.get("phase") == "choose",
              s1, s_down, s_dbus, s_up, s_ev)
    finally:
        for c in conns:
            try:
                c.close()
            except OSError:
                pass
        for s in servers:
            try:
                s.close()
            except OSError:
                pass
        proc_c.terminate()
        proc_c.wait(timeout=3)
        shutil.rmtree(rt, ignore_errors=True)


def script():
    yield 1.0
    focus_receiver()
    yield 0.3
    jobs = {"presses": presses, "escape": esc_at, "again": again, "monitors": monitors,
            "fail": fail, "client": clients, "oldtool": oldtool, "recovery": recovery}
    for what in WHAT:
        print(f"-- {what}", flush=True)
        yield from jobs[what]()


receiver = subprocess.Popen([sys.executable, "-c", RECEIVER, TYPED],
                            env={**os.environ, "QT_QPA_PLATFORM": "wayland", "QT_WAYLAND_SHELL_INTEGRATION": "xdg-shell"})
if os.path.exists(TYPED):
    os.unlink(TYPED)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "window"))
from pointer import Pointer  # noqa: E402

pointer = Pointer()
steps, clock = script(), QtCore.QTimer(singleShot=True)


def done(code):
    print(f"TOTAL {len(passed) + len(bad)} PASS {len(passed)} FAIL {len(bad)}")
    receiver.kill()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        if bad:
            print(f"failed: {bad}")
        done(bool(bad))


clock.timeout.connect(step)


def broken(*what):
    sys.__excepthook__(*what)
    check(f"the script itself: {what[1]!r}", False)
    time.sleep(0.2)
    done(1)


sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(300, step)
p.app.exec()
