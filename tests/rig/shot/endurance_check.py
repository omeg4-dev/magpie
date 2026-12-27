"""Does the service stay the same size, sleep when nothing happens, handle races, and is capture.c clean under sanitizers?

    tests/rig/shot/run.sh endurance_check.py [200]          200 screenshots, memory breakdown, then both 30 s idle checks
    tests/rig/shot/run.sh endurance_check.py shots [200]    screenshots and memory breakdown only
    tests/rig/shot/run.sh endurance_check.py idle           both 30 s idle checks only
    tests/rig/shot/run.sh endurance_check.py asan           capture.c under ASan and UBSan, mistreated
    tests/rig/shot/run.sh endurance_check.py threads        Python thread-safety checks (save/new, upscale/close, emoji/close)

AS_BEFORE=1 measures without the tool's memory measures; TRACE=1 also says which Python lines grew (and inflates every number).
"""
import collections
import ctypes
import gc
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import tracemalloc
from pathlib import Path

import cairo

os.environ["MAGPIE_SHOT"] = "qml"


def asan() -> None:
    if not os.environ.get("ASAN_BUILT"):
        work = Path(tempfile.mkdtemp(prefix="asan-"))
        from magpie.snap import capture
        code = []
        for name in capture.PROTOCOLS:
            for kind, end in (("client-header", "h"), ("private-code", "c")):
                subprocess.run(["wayland-scanner", kind, capture.NATIVE / f"{name}.xml", work / f"{name}.{end}"], check=True)
            code.append(work / f"{name}.c")
        subprocess.run(["cc", "-g", "-O1", "-Wall", "-Wextra", "-fsanitize=address,undefined", "-shared", "-fPIC", f"-I{work}", "-o",
                        work / "capture.so", capture.NATIVE / "capture.c", *code, "-lwayland-client"], check=True)
        runtime = subprocess.run(["cc", "-print-file-name=libasan.so"], capture_output=True, text=True).stdout.strip()
        env = {**os.environ, "LD_PRELOAD": runtime, "ASAN_BUILT": str(work / "capture.so"), "PYTHONMALLOC": "malloc",
               "ASAN_OPTIONS": "detect_leaks=1:abort_on_error=0:exitcode=99", "LSAN_OPTIONS": "print_suppressions=0",
               "UBSAN_OPTIONS": "print_stacktrace=1"}
        sys.exit(subprocess.run([sys.executable, __file__, "asan"], env=env).returncode)
    from magpie.snap import capture
    capture.build = lambda: Path(os.environ["ASAN_BUILT"])

    def hypr(*args):
        return subprocess.run(["hyprctl", *args], capture_output=True, text=True, timeout=5).stdout.strip()

    def fds():
        return len(os.listdir("/proc/self/fd"))

    lib = capture._Library()

    def grab(tag):
        try:
            got = lib.grab()
            return {n: v[:2] for n, v in got.items()}
        except (OSError, ValueError) as error:
            return f"{tag}: {error}"

    for _ in range(4):
        grab("warm")
    before = fds()
    for _ in range(100):
        lib.rest()                                   # pages given back between grabs
        last = grab("normal")
    print("normal x100:", last, "fds", before, "->", fds(), flush=True)

    def churn(commands, stop):
        n = 0
        while not stop.is_set():
            hypr(*commands[n % len(commands)])
            n += 1
            time.sleep(0.03)

    mode = 'hl.monitor({{ output = "R2", mode = "{}", position = "2048x0", scale = 1 }})'
    for name, commands in (("monitor comes and goes", [("output", "create", "headless", "R3"), ("output", "remove", "R3")]),
                           ("resized", [("eval", mode.format("1280x720")), ("eval", mode.format("1920x1080"))])):
        stop, seen = threading.Event(), collections.Counter()
        other = threading.Thread(target=churn, args=(commands, stop))
        other.start()
        begin = time.time()
        while time.time() - begin < 8:
            seen[str(grab(name))] += 1
        stop.set()
        other.join()
        print(name, dict(seen.most_common(6)), "fds", fds(), flush=True)
    hypr("output", "remove", "R3")
    hypr("eval", mode.format("1920x1080"))
    time.sleep(0.5)
    print("after churn:", grab("after"), "fds", fds(), flush=True)
    for _ in range(10):
        fd = lib.c.cap_fd(lib.handle)
        if fd >= 0:
            with socket.socket(fileno=os.dup(fd)) as cut:
                cut.shutdown(socket.SHUT_RDWR)
        last = grab("cut")
    print("cut x10, last:", last, "fds", fds(), flush=True)
    lib.close()
    print("closed, fds", fds(), flush=True)
    sys.exit(0)                                      # leak report comes at exit


if sys.argv[1:] == ["asan"]:
    asan()

from magpie.snap import app as program  # noqa: E402
from PySide6 import QtCore, QtQuick  # noqa: E402

program.lean()
sys.setswitchinterval(0.0005)
TRACE = bool(os.environ.get("TRACE"))
if os.environ.get("AS_BEFORE"):                      # the numbers to compare with: no tuning of malloc, nothing given back
    program.frugal = lambda: None
    program.Program.rest = lambda self: None
p = program.Program()

MODE = "all"
COUNT = 200
args = sys.argv[1:]
if args and args[0] in ("shots", "idle", "threads"):
    MODE = args[0]
    if len(args) > 1 and args[1].isdigit():
        COUNT = int(args[1])
elif args and args[0].isdigit():
    COUNT = int(args[0])


def smaps_total():
    text = Path("/proc/self/smaps_rollup").read_text()
    return {k: int(re.search(rf"^{k}:\s+(\d+)", text, re.M).group(1)) / 1024 for k in ("Rss", "Pss", "Private_Dirty")}


def smaps_by_owner():
    pss, rss, name = collections.Counter(), collections.Counter(), ""
    for line in Path("/proc/self/smaps").read_text().splitlines():
        if re.match(r"^[0-9a-f]+-[0-9a-f]+ ", line):
            parts = line.split(None, 5)
            path = parts[5] if len(parts) > 5 else "[anon]"
            name = next((label for key, label in (("magpie-shot", "capture buffers"), ("nvidia", "nvidia"), ("/dev/dri", "dri"), ("Qt", "Qt libs"),
                         ("PySide", "Qt libs"), ("heap", "heap"), ("[anon", "anon"), ("memfd", "other memfd"), ("/fonts", "fonts"),
                         ("fontconfig", "fonts"), ("numpy", "numpy"), ("PIL", "PIL"), (".so", "other libs")) if key in path), "other")
        elif line.startswith("Pss:"):
            pss[name] += int(line.split()[1])
        elif line.startswith("Rss:"):
            rss[name] += int(line.split()[1])
    return {k: round(v / 1024, 1) for k, v in pss.most_common()}, {k: round(v / 1024, 1) for k, v in rss.most_common()}


def capture_memfd_stats():
    count, size, rss, pss = 0, 0, 0, 0
    in_cap = False
    for line in Path("/proc/self/smaps").read_text().splitlines():
        if re.match(r"^[0-9a-f]+-[0-9a-f]+ ", line):
            in_cap = "magpie-shot" in line
            if in_cap:
                count += 1
        elif in_cap:
            if line.startswith("Size:"):
                size += int(line.split()[1])
            elif line.startswith("Rss:"):
                rss += int(line.split()[1])
            elif line.startswith("Pss:"):
                pss += int(line.split()[1])
    return {"mappings": count, "size_mb": round(size / 1024, 1), "rss_mb": round(rss / 1024, 1), "pss_mb": round(pss / 1024, 1)}


def gpu():
    try:
        text = subprocess.run(["nvidia-smi", "-q", "-d", "PIDS"], capture_output=True, text=True, timeout=10).stdout
        found = re.search(rf"Process ID\s+: {os.getpid()}\b.*?Used GPU Memory\s+: (\d+) MiB", text, re.S)
        if found:
            return int(found.group(1))
    except (OSError, subprocess.SubprocessError):
        pass
    total_kib = 0
    for fd in os.listdir("/proc/self/fdinfo"):
        try:
            info = Path(f"/proc/self/fdinfo/{fd}").read_text()
        except OSError:
            continue
        for m in re.finditer(r"^drm-memory-\w+:\s+(\d+)\s*(KiB|MiB)?", info, re.M):
            val, unit = int(m.group(1)), m.group(2)
            total_kib += val * 1024 if unit == "MiB" else val
    return round(total_kib / 1024) if total_kib else None


def items():
    seen, todo = 0, [w.contentItem() for w in p.app.allWindows() if isinstance(w, QtQuick.QQuickWindow)]
    while todo:
        item = todo.pop()
        seen += 1
        todo.extend(item.childItems())
    return seen


def provider_breakdown():
    by_prefix = collections.Counter()
    for k, img in p.provider.kept.items():
        by_prefix[k.partition("/")[0]] += img.sizeInBytes()
    return {k: round(v / 2**20, 2) for k, v in by_prefix.most_common()}


WORKING: dict[int, dict] = {}                        # screenshots done -> what is held between two of them, without a rest


def line(n):
    gc.collect()
    m = smaps_total()
    objs = gc.get_objects()
    kinds = collections.Counter(type(o).__name__ for o in objs)
    qobjs = sum(1 for o in objs if isinstance(o, QtCore.QObject))
    print(f"n={n:3d} rss={m['Rss']:.0f} pss={m['Pss']:.0f} dirty={m['Private_Dirty']:.0f} MB fds={len(os.listdir('/proc/self/fd'))} "
          f"threads={len(os.listdir('/proc/self/task'))} items={items()} qobjects={qobjs} pyobjects={sum(kinds.values())} "
          f"surfaces={kinds.get('ImageSurface', 0)} provider={len(p.provider.kept)}/{sum(i.sizeInBytes() for i in p.provider.kept.values()) >> 20}MB "
          f"gpu={gpu()}MB", flush=True)
    WORKING[n] = m
    return kinds


def threads():
    out = {}
    for tid in os.listdir("/proc/self/task"):
        try:
            status = Path(f"/proc/self/task/{tid}/status").read_text()
            stat = Path(f"/proc/self/task/{tid}/stat").read_text().rsplit(")", 1)[1].split()
        except OSError:
            continue
        name = re.search(r"^Name:\s+(.*)$", status, re.M).group(1)
        out[tid] = (name, int(re.search(r"^voluntary_ctxt_switches:\s+(\d+)", status, re.M).group(1)), int(stat[11]) + int(stat[12]))
    return out


def proc_cpu_ticks():
    stat = Path("/proc/self/stat").read_text().rsplit(")", 1)[1].split()
    return int(stat[11]) + int(stat[12])


frames = [0]


def rest(name):
    """30 s in which the script itself sleeps in Qt's loop too."""
    before, drawn, cpu_before = threads(), frames[0], proc_cpu_ticks()
    yield 30.0
    after, cpu_after = threads(), proc_cpu_ticks()
    woke = collections.Counter()
    ticks = 0
    for tid, (thread, switches, cpu) in after.items():
        old = before.get(tid, (thread, 0, 0))
        woke[thread] += switches - old[1]
        ticks += cpu - old[2]
    proc_ms = (cpu_after - cpu_before) * 1000 / os.sysconf("SC_CLK_TCK")
    print(f"REST {name}: proc_cpu {proc_ms:.0f} ms, task_cpu {ticks * 1000 / os.sysconf('SC_CLK_TCK'):.0f} ms, "
          f"{sum(woke.values()) / 30:.1f} wake-ups/s, {frames[0] - drawn} frames, "
          f"by thread {dict((k, v) for k, v in woke.most_common() if v)}", flush=True)


def wait_for(pred, limit=2.0, step=0.015):
    end = time.monotonic() + limit
    while not pred() and time.monotonic() < end:
        yield step


def settle(limit=4.0):
    yield from wait_for(lambda: p.snap.phase == "idle" and not p.finish.busy(), limit=limit, step=0.02)


def drag(tool, a, b):
    d = p.board.dpr
    p.board.setTool(tool)
    p.board.press(a[0] / d, a[1] / d, 1, 0)
    for k in (0.3, 0.6, 1.0):
        p.board.move((a[0] + (b[0] - a[0]) * k) / d, (a[1] + (b[1] - a[1]) * k) / d, 0)
    p.board.release(b[0] / d, b[1] / d, 0)


def key(which, index=0):
    p.snap.key(index, which, "", 0, True, False)
    p.snap.key(index, which, "", 0, False, False)


REST_S = float(os.environ.get("REST_S", "13"))       # longer than the tool waits before it gives memory back
MARKS = sorted({1, 20, 50, COUNT} & set(range(COUNT + 1)))
AT_REST: dict[int, dict] = {}                        # screenshots done -> what was held then, after a rest
bad, passed = [], []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    (passed if ok else bad).append(name)


def frozen():
    """Key press to the frozen screen having been drawn, seen from inside, in ms; and how long `trigger` itself took."""
    snap, K = p.snap, QtCore.Qt.Key
    swapped = []

    def seen():                                  # on the thread that draws: only take the time
        swapped.append(time.perf_counter())

    for stage in snap.stages:
        stage.win.frameSwapped.connect(seen, QtCore.Qt.ConnectionType.DirectConnection)
    begin = time.perf_counter()
    snap.trigger("region", f"t{time.monotonic_ns()}")
    called = (time.perf_counter() - begin) * 1000
    yield 0.4
    for stage in snap.stages:
        stage.win.frameSwapped.disconnect(seen)
    took = (swapped[0] - begin) * 1000 if swapped else float("nan")
    key(K.Key_Escape)
    yield from settle()
    yield 0.2
    return took, called


def resting(n):
    """What the process holds once it has been left alone, and what the next press then costs."""
    yield REST_S
    m = smaps_total()
    AT_REST[n] = {**m, "fds": len(os.listdir("/proc/self/fd")), "threads": len(os.listdir("/proc/self/task"))}
    print(f"REST n={n:3d} rss={m['Rss']:.0f} pss={m['Pss']:.0f} gpu={gpu()} MB fds={AT_REST[n]['fds']} threads={AT_REST[n]['threads']}", flush=True)
    took = yield from frozen()
    again = yield from frozen()
    print(f"REST n={n:3d} key -> first frame {took[0]:.1f} ms after the rest (grab {took[1]:.1f}), "
          f"{again[0]:.1f} ms right after that (grab {again[1]:.1f})", flush=True)


def run_shots():
    snap, K = p.snap, QtCore.Qt.Key
    if TRACE:                                        # its own tables are tens of MB: off while memory is judged
        tracemalloc.start(8)
    line(0)
    pss0, rss0 = smaps_by_owner()
    print("MEMORY before the first press: pss=", pss0, "rss=", rss0, "cap_memfd=", capture_memfd_stats(),
          "provider=", provider_breakdown(), flush=True)
    yield from resting(0)
    first, snap20, stuck, begin = None, None, 0, time.monotonic()
    tools_cycle = ("blur", "pixelate", "pen", "highlighter", "line", "ellipse", "redact", "badge")
    for n in range(1, COUNT + 1):
        mode = ("region", "region", "monitor", "region", "all")[n % 5]
        screen = n % 2
        snap.trigger(mode, f"e{n}")
        yield from wait_for(lambda: snap.phase in ("choose", "edit"), limit=1.0)
        if snap.phase == "choose":
            snap._chosen(screen, (300, 200, 900, 600))
            yield from wait_for(lambda: snap.phase == "edit", limit=0.5)
        if snap.phase != "edit":
            stuck += 1
        else:
            if n % 3:
                drag("arrow", (420, 320), (700, 500))
                drag("rect", (500, 300), (800, 520))
                drag(tools_cycle[n % len(tools_cycle)], (450, 450), (650, 600))
                if n % 6 == 0:
                    p.board.setTool("text")
                    p.board.press(460 / p.board.dpr, 380 / p.board.dpr, 1, 0)
                    p.board.typed(f"note {n}", 6)
                    p.board.finishText()
                if n % 9 == 0:
                    p.board.undo()
                    p.board.redo()
                if n % 12 == 0:
                    sticker_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 64, 64)
                    p.board.addSticker(sticker_surf, "😀", "apple")
                if n % 25 == 1:                      # a real one, through the picker
                    p.tools.openEmoji()
                    yield 0.1
                    p.tools.emojis.choose(n % 7)
                    yield from wait_for(lambda: not p.board._held, limit=8.0)
                if n % 15 == 0 and p.board.shot is not None and p.board.renderer.cut_from is not None:
                    box = p.board.renderer.cut_from
                    p.board._cut_again((max(0, box[0] - 20), max(0, box[1] - 20), min(p.board.shot.pw, box[2] + 20), min(p.board.shot.ph, box[3] + 20)))
                    p.board.undo()
                yield 0.04
            key(K.Key_Return if n % 2 == 0 else K.Key_Escape, snap.active.index)
        yield 0.04
        if snap.phase == "edit" and n % 2:           # Esc lets go of a selected sticker first; the next one closes
            key(K.Key_Escape, snap.active.index)
        yield from settle()
        if n in MARKS:
            kinds = line(n)
            yield from resting(n)
        if n % 20 == 0:
            kinds = line(n)
            if first is None:
                first = kinds
                snap20 = tracemalloc.take_snapshot() if TRACE else None
    print(f"{COUNT} done in {time.monotonic() - begin:.0f} s, {stuck} did not reach the editor", flush=True)
    check("every screenshot reached the editor", stuck == 0, stuck)
    if 50 in AT_REST and COUNT > 50:
        # Compared while working: how much a rest gives back differs by a fifth from one run to the next, whatever came before it.
        for what in ("Rss", "Pss"):
            print(f"at rest, shot 50 and {COUNT}: {what} {AT_REST[50][what]:.0f} and {AT_REST[COUNT][what]:.0f} MB", flush=True)
            if 80 in WORKING and COUNT > 80:
                a, b = WORKING[80], WORKING[COUNT]
                check(f"{what} grows at most 5 % from shot 80 to {COUNT}", b[what] <= a[what] * 1.05, f"{a[what]:.0f} -> {b[what]:.0f} MB")
        a, b = AT_REST[50], AT_REST[COUNT]
        for what in ("fds", "threads"):              # the thumbnail thread comes and goes, the encode pool starts its last threads late
            check(f"no leaked {what}", b[what] <= a[what] + (2 if what == "threads" else 1), f"{a[what]} -> {b[what]}")
    snap_end = tracemalloc.take_snapshot() if TRACE else None
    if snap20 is not None:
        diffs = [str(d) for d in snap_end.compare_to(snap20, "lineno")[:5] if d.size_diff > 16384]
        print("tracemalloc top growth since n=20:", diffs, flush=True)
    tracemalloc.stop()
    grown = {k: v - first.get(k, 0) for k, v in line(COUNT).items() if v - first.get(k, 0) > 20} if first else {}
    print("python objects grown since n=20:", grown, flush=True)
    print("python threads:", sorted(t.name for t in threading.enumerate()), flush=True)
    p.finish.hide_now()
    yield 1.0
    pss_rest, rss_rest = smaps_by_owner()
    print("MEMORY at rest: pss=", pss_rest, "rss=", rss_rest, smaps_total(), "cap_memfd=", capture_memfd_stats(),
          "provider=", provider_breakdown(), "gpu=", gpu(), flush=True)
    ctypes.CDLL("libc.so.6").malloc_trim(0)
    print("AFTER malloc_trim(0):", smaps_total(), flush=True)
    t0 = time.monotonic()
    snap.trigger("monitor", "post-trim")
    yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
    print(f"next trigger after malloc_trim: {(time.monotonic() - t0) * 1000:.1f} ms (phase={snap.phase})", flush=True)
    key(K.Key_Escape, snap.active.index if snap.active else 0)
    yield from settle()
    p.provider.drop("emoji/")
    gc.collect()
    ctypes.CDLL("libc.so.6").malloc_trim(0)
    print("AFTER drop('emoji/') + malloc_trim(0):", smaps_total(), "provider=", provider_breakdown(), flush=True)


def run_idle():
    snap, K = p.snap, QtCore.Qt.Key
    p.finish.hide_now()
    yield 1.5
    yield from rest("nothing on screen")
    p.finish.life = 90_000
    snap.trigger("monitor", "card")
    yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
    key(K.Key_Return, snap.active.index if snap.active else 0)
    yield 2.5
    print("card up:", p.finish.card is not None and p.finish.card.up, flush=True)
    yield from rest("preview card at rest")


def run_threads():
    snap, K = p.snap, QtCore.Qt.Key
    # 1. Saving while a new screenshot starts (including Blur, Text, Badge, Sticker)
    errors = []
    for round_i in range(5):
        snap.trigger("monitor", f"race-save-{round_i}")
        yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
        drag("blur", (200, 200), (500, 450))
        p.board.setTool("text")
        p.board.press(250 / p.board.dpr, 250 / p.board.dpr, 1, 0)
        p.board.typed("concurrent", 10)
        p.board.finishText()
        drag("badge", (300, 300), (305, 305))
        key(K.Key_Return, snap.active.index)
        # Immediately start a new screenshot before shot_0 finishes export/encode
        snap.trigger("region", f"race-new-{round_i}")
        yield from wait_for(lambda: snap.phase == "choose", limit=1.0)
        snap._chosen(0, (100, 100, 600, 400))
        yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
        p.board.setTool("text")
        p.board.press(150 / p.board.dpr, 150 / p.board.dpr, 1, 0)
        p.board.typed("next", 4)
        p.board.finishText()
        key(K.Key_Escape, snap.active.index)
        yield from settle()
    check("saving while a new screenshot starts", snap.phase == "idle" and not p.finish.busy() and not errors, snap.phase, errors)

    # 2. Upscaling while closing (using a temporary fake realesrgan-ncnn-vulkan)
    from magpie.shot import upscale
    fake_dir = Path(tempfile.mkdtemp(prefix="fake-up-"))
    fake_bin = fake_dir / "realesrgan-ncnn-vulkan"
    fake_bin.write_text("#!/usr/bin/env python3\nimport sys, time\nfrom PIL import Image\n"
                        "args = sys.argv[1:]\nsrc = args[args.index('-i')+1]\ndst = args[args.index('-o')+1]\n"
                        "print('50.0%', file=sys.stderr, flush=True)\ntime.sleep(0.25)\n"
                        "im = Image.open(src)\nim.resize((im.width*4, im.height*4)).save(dst)\n")
    fake_bin.chmod(0o755)
    orig_bin = upscale.binary
    upscale.binary = lambda: str(fake_bin)
    p.tools._available = True
    snap.trigger("region", "race-up")
    yield from wait_for(lambda: snap.phase == "choose", limit=1.0)
    snap._chosen(0, (100, 100, 500, 400))
    yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
    p.tools.upscale(2)
    up_busy = p.tools.upState == "busy"
    key(K.Key_Escape, snap.active.index)
    yield from settle()
    yield 0.35
    upscale.binary = orig_bin
    check("closing while upscaling", up_busy and p.tools.upState == "idle" and snap.phase == "idle", up_busy, p.tools.upState, snap.phase)

    # 3. Emoji sharpening while closing
    snap.trigger("region", "race-emoji")
    yield from wait_for(lambda: snap.phase == "choose", limit=1.0)
    snap._chosen(0, (100, 100, 500, 400))
    yield from wait_for(lambda: snap.phase == "edit", limit=1.0)
    orig_sharpen = sys.modules["magpie.shot.emoji"].sharpen
    orig_up_avail = sys.modules["magpie.shot.emoji"].upscale_available

    def slow_sharpen(plat, ch, root=None):
        time.sleep(0.25)
        from PIL import Image
        return Image.new("RGBA", (128, 128), (255, 0, 0, 255))

    sys.modules["magpie.shot.emoji"].sharpen = slow_sharpen
    sys.modules["magpie.shot.emoji"].upscale_available = lambda: True
    p.tools.openEmoji()
    p.tools.emojis.choose(0)
    yield 0.05
    key(K.Key_Escape, snap.active.index)
    yield from settle()
    yield 0.35
    sys.modules["magpie.shot.emoji"].sharpen = orig_sharpen
    sys.modules["magpie.shot.emoji"].upscale_available = orig_up_avail
    check("closing while an emoji is sharpened", not p.tools.emojis.sharpening and not p.board._held and snap.phase == "idle",
          p.tools.emojis.sharpening, p.board._held, snap.phase)

    # 4. Concurrent Renderer (snap-effects_0 vs shot_0) stress check
    from magpie.shot.model import Blur
    from magpie.snap.marks import Painting
    surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 640, 480)
    r = Painting(surf)
    race_errs = []

    def eff_worker(tid):
        try:
            for i in range(60):
                b = Blur(p0=(10 + (i + tid) % 5, 10), p1=(120 + i, 120 + i), strength=14.0)
                r.make_effect(b)
                if i % 5 == 0:
                    r.rough("blur", 14.0)
        except Exception as exc:
            race_errs.append((tid, repr(exc)))

    ts = [threading.Thread(target=eff_worker, args=(i,)) for i in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    check("one renderer on four threads", not race_errs and 0 < len(r._effects) <= 65, race_errs, len(r._effects))


def script():
    yield 2.0
    for window in p.app.allWindows():
        window.frameSwapped.connect(lambda: frames.__setitem__(0, frames[0] + 1), QtCore.Qt.ConnectionType.QueuedConnection)
    if MODE in ("all", "shots"):
        yield from run_shots()
    if MODE in ("all", "idle"):
        yield from run_idle()
    if MODE in ("all", "threads"):
        yield from run_threads()


steps, clock = script(), QtCore.QTimer(singleShot=True)


def step():
    try:
        clock.start(round(next(steps) * 1000))
    except StopIteration:
        print(f"TOTAL {len(passed) + len(bad)} PASS {len(passed)} FAIL {len(bad)}")
        sys.stdout.flush()
        os._exit(bool(bad))


def broken(*what):
    sys.__excepthook__(*what)
    sys.stderr.flush()
    time.sleep(0.2)
    os._exit(1)


clock.timeout.connect(step)
sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm)
QtCore.QTimer.singleShot(100, step)
p.app.exec()
