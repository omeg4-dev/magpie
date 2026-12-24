#!/usr/bin/env python3
"""What happens to a window that lives for weeks. usage: rough.py [gpu] [life] [files] [monitors]   (each on a desktop of its own)"""
import os
import subprocess
import sys
import time

from desk import MASTER, Desk

DESTROY = '''
import ctypes
from PySide6 import QtCore
def destroy(done=[]):
    if done: return
    done.append(1)
    egl = ctypes.CDLL("libEGL.so.1")
    for name in ("eglGetCurrentDisplay", "eglGetCurrentContext"): getattr(egl, name).restype = ctypes.c_void_p
    display, context = egl.eglGetCurrentDisplay(), egl.eglGetCurrentContext()
    egl.eglMakeCurrent(ctypes.c_void_p(display), None, None, None)
    egl.eglDestroyContext(ctypes.c_void_p(display), ctypes.c_void_p(context))
w.destroyer = destroy
w.win.afterFrameEnd.connect(destroy, QtCore.Qt.ConnectionType.DirectConnection)
w.win.requestUpdate()
'''


TILES = "[p for p in _all(w.panel) if p.property('frozen') is False and p.property('key') and p.isVisible()]"
BLANK = f"[p.property('key')[:8] for p in {TILES} if not p.property('broken') and p.childItems()[1].property('implicitWidth') != p.property('pw')]"
SHOWN = f"len({TILES})"
KEPT = f"len([p for p in {TILES} if ui.pictures.provider.has(p.property('key'))])"


def works(d, what):
    """Opens, shows its list, takes keys, closes."""
    d.open()
    d.keys("Tab", "Tab", "Tab")
    d.soon(f"{what}: opens and takes keys", lambda: {k: d.ui()[k] for k in ("open", "mode", "total")}, {"open": True, "mode": "screenshots", "total": 260})
    d.keys("Esc")
    d.soon(f"{what}: closes", lambda: d.ui()["up"], False)
    time.sleep(0.15)


def gpu(d):
    works(d, "with a card")
    d.check("draws with the card", d.soft(), False)
    d.open("screenshots")
    d.ask("ui.select(5)")
    d.keys("Space")
    d.soon("the sixth picture is large", lambda: (d.ui()["at"], d.ui()["big"]), (5, True))
    time.sleep(0.4)
    d.ask(f"exec({DESTROY!r}, {{'w': w}})")
    time.sleep(0.3)
    began = time.monotonic()
    d.ask("w.win.requestUpdate()")                      # nothing is noticed before something wants to be drawn
    d.wait(lambda: d.soft() is True, 20, "the software window")
    d.wait(lambda: (d.ui() or {}).get("frames", 0) > 0, 10, "its first frame")
    print(f"     back after {time.monotonic() - began:.1f} s")
    d.check("the card is lost: the same picture again, in software", {k: d.ui()[k] for k in ("open", "mode", "at", "big")}, {"open": True, "mode": "screenshots", "at": 5, "big": True})
    d.keys("Esc", "Esc")
    d.soon("and it still listens", lambda: d.ui()["open"], False)
    works(d, "in software")
    d.ask("w._again.start(10)")
    d.wait(lambda: d.soft() is False, 20, "the card again")
    time.sleep(1.2)
    works(d, "with the card again")
    d.open()
    d.ask(f"exec({DESTROY!r}, {{'w': w}})")
    time.sleep(0.3)
    d.ask("w.close()")
    d.wait(lambda: (d.ui() or {}).get("up") is False, 20, "it to close")
    time.sleep(0.5)
    d.call("View", "grid")
    d.wait(lambda: d.soft() is True and d.ui()["settled"], 20, "a window whose card was lost while hidden")
    d.check("the card is lost while hidden: opens where it was asked to", {k: d.ui()[k] for k in ("open", "mode")}, {"open": True, "mode": "grid"})
    d.close_it()
    p = d.procs[-1]
    p.terminate()
    p.wait(5)
    d.start("window", p.args, {**d.env, "__EGL_VENDOR_LIBRARY_FILENAMES": "/nonexistent.json", "LIBGL_ALWAYS_SOFTWARE": "0"})
    d.wait(lambda: d.soft() is not None, 20, "a window without a driver")
    d.call("View", "clipboard")
    d.wait(lambda: d.soft() is True, 20, "software from the start")
    time.sleep(1.5)
    d.close_it() if (d.ui() or {}).get("open") else None
    works(d, "no driver at all")


def life(d):
    shipped = [sys.executable, "-m", "magpie"]
    env = {k: v for k, v in d.env.items()}

    def run(*argv, **more):
        return subprocess.run([*shipped, *argv], env={**env, **more}, capture_output=True, text=True, timeout=30)

    d.check("a second one steps back", run("window").returncode, 75)
    d.check("the config asks for the old window: this one ends for good", run("window", MAGPIE_WINDOW="gtk").returncode, 75)
    began = time.monotonic()
    d.check("`magpie view` shows the one that is there", (run("view", "--mode", "starred").returncode, d.ui()["mode"]), (0, "starred"))
    print(f"     in {time.monotonic() - began:.2f} s")
    d.close_it()
    d.check("without the systemd of this machine", d.calls("systemctl"), [])
    p = d.procs[-1]
    p.kill()
    p.wait(5)
    began = time.monotonic()
    d.check("killed: `magpie view` starts another one", run("view", "--mode", "clipboard").returncode, 0)
    print(f"     in {time.monotonic() - began:.2f} s")
    time.sleep(0.8)
    d.keys("Enter")
    d.soon("which copies", lambda: len(d.calls("wl-copy")), 1)
    found = [int(x) for x in os.listdir("/proc") if x.isdigit() and str(d.tmp).encode() in _read(f"/proc/{x}/environ") and b"magpie\0window" in _read(f"/proc/{x}/cmdline")]
    d.check("there is exactly one", len(found), 1)
    for pid in found:
        os.kill(pid, 15)
    d.wait(lambda: not any(os.path.exists(f"/proc/{pid}") for pid in found), 5, "it to end")
    d.check("and it ends when it is told to", True)


def _read(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def files(d):
    import sqlite3

    works(d, "at first")
    (d.tmp / "colours/noctalia.lua").write_bytes(b"\xff\xfe local primary = rgb(")
    works(d, "damaged colours")
    (d.tmp / "colours/noctalia.lua").unlink()
    db = sqlite3.connect(d.tmp / "store/magpie.db")
    db.execute("UPDATE entry SET path = '/nowhere/gone.png' WHERE id IN (SELECT id FROM entry WHERE source = 'screenshot' ORDER BY last_seen_ms DESC LIMIT 2)")
    db.execute("UPDATE entry SET last_seen_ms = last_seen_ms")
    db.commit()
    db.close()
    d.open("screenshots")
    time.sleep(0.5)
    d.check("pictures that are gone keep their place", d.ui()["total"], 260)
    d.click(d.ask("tile(w, 0)"))
    d.soon("one of them can be selected", lambda: d.ui()["open"])
    d.keys("Ctrl+o")
    d.close_it() if d.ui()["open"] else None
    p = d.procs[-1]
    p.terminate()
    p.wait(5)
    cache = d.tmp / "cache/magpie"
    for f in cache.rglob("*"):
        if f.is_file():
            f.write_bytes(b"not what it was")
    d.window()
    works(d, "every cached file damaged")
    d.open("screenshots")
    time.sleep(0.8)
    d.check("the pictures are made again", d.ask("len(ui.pictures.provider.kept) > 10"))
    d.close_it()
    p = d.procs[-1]
    p.terminate()
    p.wait(5)
    cache.chmod(0o500)
    d.window()
    works(d, "a cache that cannot be written")
    cache.chmod(0o700)


def monitors(d):
    def output(n, state):
        code = subprocess.run(["kscreen-doctor", f"output.Virtual-{n}.{state}"], env={**d.env, "QT_QPA_PLATFORM": "wayland"}, capture_output=True, timeout=15).returncode
        time.sleep(0.8)
        return code

    d.focused = 1
    works(d, "on the second monitor")
    d.open()
    d.check("the monitor goes while the window is open on it", output(1, "disable"), 0)
    d.check("the process lives", d.ask("1"), 1)
    d.close_it() if d.ui()["open"] else None
    d.focused = 0
    works(d, "on the one that is left")
    d.check("it returns", output(1, "enable"), 0)
    d.focused = 1
    works(d, "on the returned one")
    for there in (0, 1, 0, 0):
        d.focused = there
        d.ask("ui.pictures.provider.trim(0)")
        d.open("screenshots")
        began = time.monotonic()
        time.sleep(0.3)                                         # a bitmap that was let go comes back as one clear pixel, and has to be made again
        d.soon(f"no tile stays blank after its bitmap was let go (monitor {there})", lambda: d.ask(BLANK), [], timeout=8)
        print(f"     after {time.monotonic() - began:.1f} s, {d.ask(SHOWN)} tiles, {d.ask(KEPT)} of them in memory", flush=True)
        d.check("and there are tiles", d.ask(SHOWN) > 10)
        d.close_it()


def main(names):
    code = 0
    for name in names or ("gpu", "life", "files", "monitors"):
        with Desk(1.25, second=1.0) as d:
            {"gpu": gpu, "life": life, "files": files, "monitors": monitors}[name](d)
            code |= d.done(losses=2 if name == "gpu" else 0)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
