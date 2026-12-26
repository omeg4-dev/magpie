"""snap/capture.py against the real protocol, in the nested session: speed, pixels against grim, "all monitors", a monitor
that goes and comes, the fallback, a long run, a lost connection and a compositor that does not answer. PASS or FAIL per line.

    flock ~/.cache/claude-scratch/magpie/bench.lock tests/rig/shot/run.sh capture_check.py
"""
import io
import json
import os
import signal
import socket
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy
from PIL import Image

from magpie.snap import capture

bad = []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def run(*command) -> str:
    return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout


def monitors():
    return json.loads(run("hyprctl", "-j", "monitors"))


def grim(*args):
    done = subprocess.run(["grim", "-t", "ppm", *args, "-"], capture_output=True, timeout=10, check=True)
    return numpy.asarray(Image.open(io.BytesIO(done.stdout)).convert("RGB")).astype(numpy.int16)


def rgb(data, w, h, stride):
    px = numpy.frombuffer(data, numpy.uint8, stride * h).reshape(h, stride)[:, :w * 4].reshape(h, w, 4)
    return px[:, :, 2::-1].astype(numpy.int16), px[:, :, 3]


def timed(source, count, pause=0.05):
    times, shots = [], []
    for _ in range(count):
        time.sleep(pause)
        begin = time.perf_counter()
        shots = source.grab()
        times.append((time.perf_counter() - begin) * 1000)
    return times, shots


def against_grim(shots, label):
    for s in shots:
        ours, alpha = rgb(s.data, s.pw, s.ph, s.stride)
        theirs = grim("-o", s.name)
        where = numpy.argwhere((ours != theirs).any(axis=2)) if ours.shape == theirs.shape else None
        differ = len(where) if where is not None else -1
        more = [(int(x), int(y), ours[y, x].tolist(), theirs[y, x].tolist()) for y, x in where[:4]] if differ > 0 else ""
        check(f"{label}: {s.name} {s.pw}x{s.ph} equals grim", differ == 0, f"{differ} differing pixels", more)
        check(f"{label}: {s.name} opaque", bool((alpha == 255).all()))


def rss():
    return int(next(line for line in open("/proc/self/status") if line.startswith("VmRSS")).split()[1]) / 1024


assert "R1" in [m["name"] for m in monitors()], "not the nested session"
rig = Path(os.environ.get("MAGPIE_RIG") or Path.home() / ".cache/claude-scratch/magpie/rig")
compositor = int((rig / "pid").read_text())

begin = time.perf_counter()
source = capture.Source()
source._warming.join(30)
print(f"     build and warm: {(time.perf_counter() - begin) * 1000:.0f} ms")
check("the library is there", source.lib is not None)

time.sleep(3)                                        # the windows of the invented desktop fade in
# (a) speed
times, shots = timed(source, 20)
check("20 grabs, two monitors", [s.name for s in shots] == ["R1", "R2"] and statistics.median(times) < 40,
      f"median {statistics.median(times):.1f} ms, worst {max(times):.1f} ms, best {min(times):.1f} ms")
check("nothing fell back", not capture._said, capture._said or "")

# the parts that are not pixels
windows, pointer = source.windows(shots), source.pointer()
check("windows", len(windows) == 3, [(w.title, w.x, w.y, w.width, w.height) for w in windows])
check("pointer", pointer is not None, pointer)
check("one focused, workspaces", sum(s.focused for s in shots) == 1 and all(s.workspace for s in shots))

# (b) pixels
against_grim(shots, "grab")
held = shots[0].image()
first = held.pixel(100, 100)
cut_times = []
for _ in range(10):
    begin = time.perf_counter()
    cut = shots[0].cut((0, 0, shots[0].pw, shots[0].ph))
    cut_times.append((time.perf_counter() - begin) * 1000)
check("cut of the whole R1", statistics.median(cut_times) < 8, f"median {statistics.median(cut_times):.2f} ms")

# (c) all monitors
times = []
for _ in range(10):
    begin = time.perf_counter()
    whole = capture.compose(shots)
    times.append((time.perf_counter() - begin) * 1000)
ours, _ = rgb(whole.get_data(), whole.get_width(), whole.get_height(), whole.get_stride())
theirs = grim()
same = ours.shape == theirs.shape
mean = float(numpy.abs(ours - theirs).mean()) if same else -1
check("compose has grim's size", same, f"{ours.shape[1]}x{ours.shape[0]} vs {theirs.shape[1]}x{theirs.shape[0]}")
check("compose looks like grim", same and mean < 2, f"mean difference {mean:.3f}")
check("compose in time", statistics.median(times) <= 40, f"median {statistics.median(times):.1f} ms, worst {max(times):.1f} ms")

# (d) a monitor goes and comes
second = next(m for m in monitors() if m["name"] == "R2")
run("hyprctl", "output", "remove", "R2")
time.sleep(0.8)
times, shots = timed(source, 3)
check("R2 gone: one shot", [s.name for s in shots] == ["R1"], f"{max(times):.1f} ms")
check("R2 gone: the old picture can still be read", held.pixel(100, 100) is not None)
run("hyprctl", "output", "create", "headless", "R2")
time.sleep(1.2)
times, shots = timed(source, 3)
check("R2 back: two shots", [s.name for s in shots] == ["R1", "R2"], f"{max(times):.1f} ms", [(s.pw, s.ph, s.scale) for s in shots])
against_grim(shots, "R2 back")
check("monitors changing needed no fallback", not capture._said, capture._said or "")

# a change of mode and scale, and a turned monitor
mode = f'hl.monitor({{ output = "R2", mode = "1280x720@60", position = "{second["x"]}x{second["y"]}", scale = 1 }})'
run("hyprctl", "eval", mode)
time.sleep(1.0)
_, shots = timed(source, 2)
check("R2 at another size", (shots[-1].pw, shots[-1].ph) == (1280, 720), (shots[-1].pw, shots[-1].ph))
against_grim(shots[-1:], "another size")
run("hyprctl", "eval", mode.replace("scale = 1", "scale = 1, transform = 1"))
time.sleep(1.0)
capture._said.clear()
_, shots = timed(source, 2)
check("R2 turned: upright", (shots[-1].pw, shots[-1].ph) == (720, 1280), (shots[-1].pw, shots[-1].ph), list(capture._said))
against_grim(shots[-1:], "turned")
run("hyprctl", "eval", f'hl.monitor({{ output = "R2", mode = "{second["width"]}x{second["height"]}@60", position = "{second["x"]}x{second["y"]}", '
                       f'scale = {second["scale"]}, transform = 0 }})')
time.sleep(1.0)
_, shots = timed(source, 2)
check("R2 as before", (shots[-1].pw, shots[-1].ph) == (second["width"], second["height"]))
capture._said.clear()

# (f) a long run
for _ in range(10):
    source.grab()
before, files = rss(), len(os.listdir("/proc/self/fd"))
times, shots = timed(source, 300, pause=0)
after, left = rss(), len(os.listdir("/proc/self/fd"))
check("300 grabs: memory", after - before < 5, f"{before:.1f} -> {after:.1f} MB")
check("300 grabs: descriptors", left <= files, f"{files} -> {left}")
print(f"     300 back to back: median {statistics.median(times):.1f} ms, p95 {sorted(times)[285]:.1f}, worst {max(times):.1f}")

# a connection that is lost
fd = source.lib.c.cap_fd(source.lib.handle)
with socket.socket(fileno=os.dup(fd)) as wire:
    wire.shutdown(socket.SHUT_RDWR)
times, shots = timed(source, 1)
check("lost connection: a new one at once", len(shots) == 2 and not capture._said, f"{times[0]:.1f} ms", list(capture._said))

# a compositor that does not answer
os.kill(compositor, signal.SIGSTOP)
try:
    begin = time.perf_counter()
    try:
        source.lib.grab()
        said = "it answered"
    except OSError as error:
        said = str(error)
    took = (time.perf_counter() - begin) * 1000
finally:
    os.kill(compositor, signal.SIGCONT)
check("stuck compositor: an error, not a hang", said != "it answered" and took < 700, f"{took:.0f} ms", said)
time.sleep(0.5)
_, shots = timed(source, 1)
check("and afterwards it works again", len(shots) == 2 and not capture._said, list(capture._said))

# (e) without the library
source.lib.close()
source.lib = None
times, shots = timed(source, 5)
check("grim fallback", [s.name for s in shots] == ["R1", "R2"], f"median {statistics.median(times):.0f} ms")
against_grim(shots, "fallback")

# the fake desktop, saved from a real one
folder = Path(os.environ["RIG_OUT"]) / "fake"
capture.save_fake(folder, shots, source.windows(shots), source.pointer())
fake = capture.FakeSource(folder)
again = fake.grab()
check("saved and read back", all(a.data == b.data and a.x == b.x for a, b in zip(again, shots)) and fake.windows(again) == source.windows(shots))

print("FAILED:" if bad else "all passed", *bad)
sys.exit(bool(bad))
