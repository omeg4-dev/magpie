"""A desktop of its own for the window: KWin drawing to memory, two monitors, real pointer and key events.

Everything the window reads or calls is invented or a fake in a temporary folder: store, colours, session bus, Hyprland's
socket, `wl-copy`, `xdg-open` and the sound player. The real desktop, clipboard and store are never touched.
"""
from __future__ import annotations

import ast
import base64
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

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests/rig/window")]
KEYS = {"Esc": 1, "Tab": 15, "Left": 105, "Right": 106, "Up": 103, "Down": 108, "PgUp": 104, "PgDn": 109, "Enter": 28, "Shift": 42, "Ctrl": 29, "Space": 57,
        "Del": 111, "Backspace": 14, "s": 31, "o": 24, "c": 46, "z": 21, "i": 23, "l": 38, "v": 47, "e": 18, "r": 19}      # z sits on y's key: German layout
MASTER = Path.home() / ".cache/claude-scratch/magpie/nested-store"
FAKE = '''#!/usr/bin/env python3
import json, os, sys
data = b"" if sys.stdin.isatty() or "%s" != "wl-copy" else sys.stdin.buffer.read()
with open(os.environ["DESK_CALLS"], "a") as f:
    f.write(json.dumps(["%s", sys.argv[1:], len(data), data[:200].decode("utf-8", "replace")]) + "\\n")
sys.exit("%s" == "systemctl")                       # there is no systemd here, and nothing may reach the real one
'''


def master() -> Path:
    if not (MASTER / "done").exists() or time.time() - (MASTER / "done").stat().st_mtime > 86_400:
        from showroom import build

        shutil.rmtree(MASTER, ignore_errors=True)
        MASTER.mkdir(parents=True)
        build(MASTER).db.close()
        (MASTER / "done").touch()
    return MASTER


class Desk:
    def __init__(self, scale: float = 1.0, second: float | None = None, window: bool = True, animations: bool = True, **env):
        self.scales, self.scale, self.animations, self.focused = (scale, second or scale), scale, animations, 0
        self.procs, self.checks = [], []
        self.tmp = tmp = Path(tempfile.mkdtemp(prefix="magpie-nested-"))
        self.display = f"wayland-magpie-test-{os.getpid()}"
        for name in ("run/hypr/test", "config", "cache", "data", "state", "home", "bin", "colours"):
            (tmp / name).mkdir(parents=True, mode=0o700)
        shutil.copytree(master() / "store", tmp / "store")
        (tmp / "magpie.toml").write_text(f'store = "{tmp / "store"}"\nscreenshots = "{MASTER / "Screenshots"}"\n')
        for name in ("wl-copy", "xdg-open", "pw-play", "notify-send", "systemctl"):
            (tmp / "bin" / name).write_text(FAKE % (name, name, name))
            (tmp / "bin" / name).chmod(0o755)
        self._tool()
        self._outputs()
        self._hyprland()
        self.calls_file = tmp / "calls"
        keep = {k: v for k, v in os.environ.items() if k in ("PATH", "USER", "LANG")}
        base = {**keep, "HOME": str(tmp / "home"), "XDG_RUNTIME_DIR": str(tmp / "run"), "XDG_CONFIG_HOME": str(tmp / "config"), "XDG_CACHE_HOME": str(tmp / "cache"),
                "XDG_DATA_HOME": str(tmp / "data"), "XDG_STATE_HOME": str(tmp / "state"), "LIBGL_ALWAYS_SOFTWARE": "1", "QT_FORCE_STDERR_LOGGING": "1",
                "__EGL_VENDOR_LIBRARY_FILENAMES": "/usr/share/glvnd/egl_vendor.d/50_mesa.json", "QT_ACCESSIBILITY": "0", "PYTHONUSERBASE": os.path.expanduser("~/.local"),
                "XDG_DATA_DIRS": f"{Path.home()}/.local/share:/usr/local/share:/usr/share"}
        self.start("bus", ["dbus-daemon", f"--config-file={ROOT / 'tests/rig/window/bus.conf'}", f"--address=unix:path={tmp / 'run/bus'}", "--nofork"], base)
        self.env = {**base, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={tmp / 'run/bus'}", "WAYLAND_DISPLAY": self.display, "HYPRLAND_INSTANCE_SIGNATURE": "test",
                    "MAGPIE_CONFIG": str(tmp / "magpie.toml"), "MAGPIE_BUS": "dev.omega.MagpieTest", "MAGPIE_PALETTE": str(tmp / "colours"),
                    "DESK_CALLS": str(self.calls_file), "PATH": f"{tmp / 'bin'}:{os.environ['PATH']}", "PYTHONPATH": str(ROOT / "src"), **env}
        self.start("kwin", ["dbus-run-session", "--", "kwin_wayland", "--virtual", "--width", "1920", "--height", "1080", "--output-count", "2",
                            "--no-lockscreen", "--no-global-shortcuts", "--no-kactivities", "--socket", self.display], {**base, "KWIN_WAYLAND_NO_PERMISSION_CHECKS": "1"})
        self.wait(lambda: (tmp / "run" / self.display).exists(), 15, "KWin")
        time.sleep(0.8)
        self.start("editor", [sys.executable, str(HERE / "editor.py"), str(tmp / "editor.json")], {**self.env, "QT_QPA_PLATFORM": "wayland"})
        self.input = self.start("input", [str(tmp / "fakein"), self.display], self.env)
        self.wait(lambda: self.editor()["active"], 15, "the editor to get the focus")
        if window:
            self.window()

    def _tool(self):
        for kind, name in (("client-header", "fake-input-client.h"), ("private-code", "fake-input.c")):
            subprocess.run(["wayland-scanner", kind, HERE / "fake-input.xml", self.tmp / name], check=True)
        subprocess.run(["cc", "-O1", "-w", f"-I{self.tmp}", "-o", self.tmp / "fakein", HERE / "fakein.c", self.tmp / "fake-input.c", "-lwayland-client", "-lm"], check=True)

    def _outputs(self):
        (self.tmp / "config" / "kwinoutputconfig.json").write_text(json.dumps([
            {"name": "outputs", "data": [{"connectorName": f"Virtual-{n}", "scale": self.scales[n], "mode": {"width": 1920, "height": 1080, "refreshRate": 60000}} for n in (0, 1)]},
            {"name": "setups", "data": [{"lidClosed": False, "outputs": [
                {"enabled": True, "outputIndex": n, "position": {"x": round(n * 1920 / self.scale), "y": 0}, "priority": n} for n in (0, 1)]}]}]))
        (self.tmp / "config" / "kxkbrc").write_text("[Layout]\nLayoutList=de\nUse=true\n")

    def _hyprland(self):
        server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        server.bind(str(self.tmp / "run/hypr/test/.socket.sock"))
        server.listen(8)

        def serve():
            while True:
                try:
                    c, _ = server.accept()
                except OSError:
                    return
                with c:
                    if "monitors" in c.recv(4096).decode():
                        out = [{"name": f"Virtual-{n}", "x": round(n * 1920 / self.scale), "y": 0, "width": 1920, "height": 1080, "scale": self.scales[n],
                                "focused": n == self.focused} for n in (0, 1)]
                    else:
                        out = {"option": "animations:enabled", "bool": self.animations, "set": True}
                    c.sendall(json.dumps(out).encode())

        threading.Thread(target=serve, daemon=True).start()

    # -- processes and questions -------------------------------------------------------------------------

    def start(self, name, argv, env):
        p = subprocess.Popen(argv, env=env, stdout=open(self.tmp / f"{name}.log", "a"), stderr=subprocess.STDOUT, stdin=subprocess.PIPE, text=True,
                             start_new_session=True, cwd=str(self.tmp))
        self.procs.append(p)
        return p

    def window(self, **env):
        p = self.start("window", [sys.executable, str(HERE / "window.py"), "window"], {**self.env, **env})
        self.back()
        self.wait(lambda: not self.ask("w.up") and self.ask("w._ahead is None and w._ready_for != ()"), 15, "the window to be warm")
        return p

    def back(self):
        self.wait(lambda: self.ask("1") == 1, 20, "the window process")

    def soft(self):
        return self.ask("__import__('sys').modules['magpie.window.app'].SOFTWARE")

    def call(self, method, *args):
        r = subprocess.run(["gdbus", "call", "--session", "--dest", self.env["MAGPIE_BUS"], "--object-path", "/dev/omega/MagpieWindow", "--method",
                            f"dev.omega.MagpieWindow.{method}", *args], env=self.env, capture_output=True, text=True, timeout=15)
        return r.stdout if r.returncode == 0 else None

    def ask(self, code):
        out = self.call("Probe", base64.b64encode(code.encode()).decode())        # gdbus reads escapes into anything else
        said = None if out is None else json.loads(ast.literal_eval(out)[0])
        assert not (isinstance(said, dict) and set(said) == {"error"}), f"{code[:80]}: {said}"
        return said

    def ui(self):
        return self.ask("state(w)")

    def open(self, mode="clipboard"):
        self.call("View", mode)
        self.wait(lambda: self.ui()["settled"], 5, "the window to settle")
        time.sleep(0.1)

    def close_it(self):
        self.ask("w.close()")
        self.wait(lambda: not self.ui()["up"], 5, "the window to close")
        time.sleep(0.15)

    def calls(self, program=None):
        rows = [json.loads(x) for x in self.calls_file.read_text().splitlines()] if self.calls_file.exists() else []
        return [r for r in rows if program in (None, r[0])]

    def editor(self):
        try:
            return json.loads((self.tmp / "editor.json").read_text())
        except (OSError, ValueError):
            return {"text": "", "clicks": 0, "active": False, "drop": None}

    def stop(self):
        for p in reversed(self.procs):
            if p.poll() is None:
                try:
                    os.killpg(p.pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
        for p in self.procs:
            try:
                p.wait(3)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)

    def wait(self, pred, timeout=5.0, what="condition"):
        end = time.monotonic() + timeout
        while True:
            if value := pred():
                return value
            if time.monotonic() > end:
                raise AssertionError(f"timed out waiting for {what}\n" + "".join(f"--- {p.name}\n{p.read_text()[-1500:]}" for p in self.tmp.glob("*.log")))
            time.sleep(0.03)

    # -- hands ---------------------------------------------------------------------------------------------

    def say(self, *lines):
        self.input.stdin.write("".join(x + "\n" for x in lines))
        self.input.stdin.flush()
        time.sleep(0.1 + sum(float(x[2:]) for x in lines if x.startswith("s ")) / 1000)

    def keys(self, *names):
        for name in names:
            *mods, key = name.split("+")
            down = [KEYS[k] for k in (*mods, key)]
            self.say(*[f"d {k}" for k in down], "s 15", *[f"u {k}" for k in reversed(down)], "s 15")

    def click(self, spot):
        assert spot, "nothing to click on"
        self.say(f"m {spot[0]} {spot[1]}", "s 40", "b", "s 30")

    def click_on(self, name):
        self.click(self.wait(lambda: self.ask(f"find(w, {name!r})"), 3, name))

    def check(self, what, got, want=True):
        ok = got == want
        self.checks.append(ok)
        print(f"{'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f": got {got!r}, want {want!r}"), flush=True)
        return ok

    def soon(self, what, fn, want=True, timeout=3.0):
        end = time.monotonic() + timeout
        while (got := fn()) != want and time.monotonic() < end:
            time.sleep(0.03)
        return self.check(what, got, want)

    def done(self, losses: int = 0) -> int:
        log = (self.tmp / "window.log").read_text() if (self.tmp / "window.log").exists() else ""
        bad = [x for x in log.splitlines() if any(w in x for w in ("qml", "Traceback", "Error:", "QObject", "warning")) and "portal" not in x]
        lost = [x for x in bad if "QWaylandGLContext::makeCurrent" in x]
        self.check("the card was lost as often as it was taken away", len(lost), losses)
        self.check("no warnings in the window's log", [x for x in bad if x not in lost], [])
        print(f"scale {self.scale}: {sum(self.checks)} of {len(self.checks)} checks passed, logs in {self.tmp}")
        return 0 if all(self.checks) else 1

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.stop()
        if exc[0] is None and all(self.checks):
            shutil.rmtree(self.tmp, ignore_errors=True)
