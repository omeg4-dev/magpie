"""The program under test as a process of its own, the keys bound in the nested Hyprland, and the things around it.

Everything here runs inside run.sh and reaches the tool only the way the desktop does: a key press in the nested Hyprland.
`kind` is "old" (the GTK tool in the resident process) or "new" (`magpie snap`).
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from stopwatch import Hand, clock, monitors, tied  # noqa: E402

__all__ = ["HERE", "row", "table", "keep", "Under", "Beat", "page", "run_dir", "grim", "layers", "preview", "wait", "press", "CHORDS", "spread", "shots", "new_shot", "tidy"]

CHORDS = {"region": "Ctrl+Print", "monitor": "Super+Print", "all": "Alt+Print"}
BINDS = {"region": "CTRL + Print", "monitor": "SUPER + Print", "all": "ALT + Print"}
ENV = ("DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "HYPRLAND_INSTANCE_SIGNATURE", "HOME", "PATH", "PYTHONPATH", "MAGPIE_HOME",
       "MAGPIE_CONFIG", "MAGPIE_SHOT_BUS", "MAGPIE_QUIET", "XDG_STATE_HOME", "XDG_CACHE_HOME", "PYTHONDONTWRITEBYTECODE", "GTK_A11Y",
       "GTK_USE_PORTAL", "GDK_DEBUG", "NO_AT_BRIDGE", "QT_ACCESSIBILITY", "RIG_CALLS", "RIG_OUT")


def run_dir() -> Path:
    return Path(os.environ["RIG_OUT"]).parent


def wait(test, timeout: float = 5.0, step: float = 0.01):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        got = test()
        if got:
            return got
        time.sleep(step)
    return None


def spread(values: list[float]) -> dict:
    s = sorted(values)
    if not s:
        return {"n": 0, "median": float("nan"), "p95": float("nan"), "max": float("nan")}
    n = len(s)
    mid = s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2
    return {"n": n, "median": round(mid, 2), "p95": round(s[min(n - 1, int(n * 0.95))], 2), "max": round(s[-1], 2)}


def row(name: str, old, new, target: str = "", ok: bool | None = None) -> tuple:
    """One line of a result table. `old` and `new` are lists of numbers or ready text; `ok` None: nothing to pass."""
    return name, old, new, target, ok


def table(rows: list, title: str = "") -> int:
    """Print old | new | target | PASS/FAIL (median / p95 / worst, runs); returns how many FAIL."""
    def cell(v) -> str:
        if v is None:
            return "-"
        if isinstance(v, str):
            return v
        s = spread(v)
        return f"{s['median']:.1f} / {s['p95']:.1f} / {s['max']:.1f} ({s['n']})" if s["n"] else "-"

    cells = [(n, cell(o), cell(w), t, "" if ok is None else "PASS" if ok else "FAIL") for n, o, w, t, ok in rows]
    head = (title or "median / p95 / worst (runs)", "old", "new", "target", "")
    widths = [max(len(c[i]) for c in (head, *cells)) for i in range(5)]
    print()
    for c in (head, *cells):
        print("  ".join(f"{v:{w}}" for v, w in zip(c, widths)).rstrip(), flush=True)
    return sum(1 for r in rows if r[4] is False)


def keep(name: str, data) -> None:
    """The raw numbers of a run, as JSON in $RIG_OUT."""
    with open(os.path.join(os.environ["RIG_OUT"], f"{name}.json"), "w") as f:
        json.dump(data, f, indent=1)


def hyprctl(*args: str) -> str:
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True, check=True).stdout


def layers() -> dict[str, list[str]]:
    """Namespaces of the layer surfaces that are mapped, per monitor."""
    got = json.loads(hyprctl("-j", "layers"))
    return {name: [x["namespace"] for level in m["levels"].values() for x in level] for name, m in got.items()}


def tool_surfaces(preview: bool = False) -> list[str]:
    """What of either tool is on the screen right now. The picture in the corner after saving counts only when asked for."""
    return [f"{mon}:{ns}" for mon, names in layers().items() for ns in names if ns.startswith("magpie") and (preview or not ns.endswith("-preview"))]


def preview() -> list[str]:
    return [s for s in tool_surfaces(preview=True) if s.endswith("-preview")]


def grim(path, output: str | None = None):
    """The monitor (or all of them) as it is, as a Pillow picture."""
    from PIL import Image

    subprocess.run(["grim", *(["-o", output] if output else []), str(path)], check=True)
    return Image.open(path).convert("RGB")


def shots() -> set[str]:
    return {os.path.join(d, f) for d, _, files in os.walk(os.environ["RIG_SHOTS"]) for f in files if f.endswith(".png")}


def new_shot(before: set[str], timeout: float = 6) -> str | None:
    got = wait(lambda: shots() - before, timeout)
    return sorted(got)[-1] if got else None


def press(hand: Hand, mode: str) -> float:
    """The real key; returns the time Print went down."""
    sent = hand.do(*Hand.chord(CHORDS[mode]))
    return next(s.at for s in sent if s.what == Hand.down("Print"))


def page(w: int, h: int, dark: bool = False):
    """An invented page: headings, lines of text, boxes. Never anybody's screen."""
    from PIL import Image, ImageDraw, ImageFont

    bg, ink, soft = ((24, 26, 31), (220, 222, 228), (52, 56, 66)) if dark else ((250, 250, 252), (34, 36, 44), (222, 226, 234))
    im = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(im)
    try:
        big = ImageFont.truetype("/usr/share/fonts/noto/NotoSans-Bold.ttf", 34)
        small = ImageFont.truetype("/usr/share/fonts/noto/NotoSans-Regular.ttf", 17)
    except OSError:
        big = small = ImageFont.load_default()
    d.rectangle((0, 0, w, 56), fill=soft)
    d.text((24, 6), "Bird watching weekly", font=big, fill=ink)
    words = ("The magpie on the balcony has found the silver spoon again and nobody is surprised except the owner of the spoon "
             "who had put it there to dry").split()
    y, i = 90, 0
    while y < h - 40:
        if (y // 26) % 9 == 0:
            d.rounded_rectangle((24, y, w - 24, min(h - 20, y + 120)), 12, fill=soft)
            d.text((44, y + 18), f"Sighting no. {y // 26}", font=big, fill=ink)
            y += 146
            continue
        x = 24
        while x < w - 160:
            word = words[i % len(words)]
            d.text((x, y), word, font=small, fill=ink)
            x += d.textlength(word + "  ", font=small)
            i += 1
        y += 26
    return im


class Beat:
    """beat.py running; `events()` is what its window has heard so far."""

    def __init__(self, *args: str) -> None:
        import queue
        import threading

        self.p = subprocess.Popen([sys.executable, str(HERE / "beat.py"), *args], stdout=subprocess.PIPE, text=True, env=_plain(), preexec_fn=tied)
        self.q: queue.Queue = queue.Queue()

        def read():
            for line in self.p.stdout:
                self.q.put(line.split())

        threading.Thread(target=read, daemon=True).start()
        assert self.q.get(timeout=20) == ["ready"], "beat.py did not come up"
        self.heard: list[tuple[float, str, int]] = []
        time.sleep(0.2)

    def events(self) -> list[tuple[float, str, int]]:
        while not self.q.empty():
            at, what, code = self.q.get()
            self.heard.append((float(at), what, int(code)))
        return self.heard

    def window(self) -> tuple[float, float, float, float]:
        """Where the ears window is, logical, in the desktop's layout."""
        c = next(c for c in json.loads(hyprctl("-j", "clients")) if c["title"] == "Invented input")
        return (*c["at"], *c["size"])

    def stop(self) -> None:
        self.p.terminate()
        self.p.wait(timeout=5)


def _plain() -> dict:
    return {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}


class Under:
    def __init__(self, kind: str, env: dict | None = None) -> None:
        assert kind in ("old", "new")
        self.kind, self.more, self.p = kind, env or {}, None
        monitors()                                       # refuses any session but the nested one
        self.folder = run_dir() / "under"
        self.folder.mkdir(exist_ok=True)
        self.log = self.folder / f"{kind}.log"
        # Also for whatever the fallback starts by itself: the copy of a screenshot never touches the real desktop's flag.
        (self.folder / "sitecustomize.py").write_text(
            "import os\nfrom pathlib import Path\ntry:\n    from magpie.shot import output\n    output.IGNORE_FLAG = Path(os.environ['MAGPIE_QUIET'])\n"
            "except ImportError:\n    pass\n")
        if str(self.folder) not in os.environ["PYTHONPATH"].split(":"):
            os.environ["PYTHONPATH"] = f"{os.environ['PYTHONPATH']}:{self.folder}"

    @property
    def name(self) -> str:
        return "dev.omega.Magpie" if self.kind == "old" else os.environ["MAGPIE_SHOT_BUS"]

    def env(self) -> dict:
        env = {**_plain(), "MAGPIE_SHOT": "gtk" if self.kind == "old" else "qml", **self.more}
        if self.kind == "old":
            env.update(MAGPIE_WINDOW="qml", GSK_RENDERER="gl", GDK_BACKEND="wayland", LD_PRELOAD="libgtk4-layer-shell.so")
        return env

    def pid(self) -> int | None:
        got = subprocess.run(["gdbus", "call", "--session", "--dest", "org.freedesktop.DBus", "--object-path", "/org/freedesktop/DBus", "--method",
                              "org.freedesktop.DBus.GetConnectionUnixProcessID", self.name], capture_output=True, text=True)
        return int(got.stdout.split()[1].rstrip(",)")) if got.returncode == 0 else None

    def start(self, warm: float = 3.0) -> "Under":
        command = [sys.executable, str(HERE / "old_tool.py")] if self.kind == "old" else [sys.executable, "-m", "magpie", "snap"]
        if self.kind == "new" and os.environ.get("RIG_SLOW"):          # the scripts' own check that they can say FAIL
            command = [sys.executable, str(HERE / "measure_slow.py")]
        out = open(self.log, "a")
        self.p = subprocess.Popen(command, env=self.env(), stdout=out, stderr=out, stdin=subprocess.DEVNULL, preexec_fn=tied)
        if not wait(lambda: self.p.poll() is not None or self.pid(), 20, 0.1) or self.p.poll() is not None:
            raise RuntimeError(f"the {self.kind} tool does not come up:\n{self.log.read_text()[-2000:]}")
        time.sleep(warm)                                 # warm windows, as after a login
        return self

    def alive(self) -> bool:
        return self.pid() is not None

    def kill(self) -> None:
        """Like a crash: whoever has the name is gone."""
        pid = self.pid()
        if pid:
            os.kill(pid, signal.SIGKILL)
        if self.p:
            self.p.kill()
            self.p.wait(timeout=5)
        wait(lambda: self.pid() is None, 5)

    def stop(self) -> None:
        pid = self.pid()                                 # it may be one that the fallback started
        for p in {pid, self.p.pid if self.p and self.p.poll() is None else None} - {None}:
            try:
                os.kill(p, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if self.p:
            try:
                self.p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.p.kill()
        wait(lambda: self.pid() is None, 5)
        self.unbind()

    # -- the keys -------------------------------------------------------------------------------------

    def script(self) -> Path:
        """A copy of ~/.config/hypr/screenshot.sh for the sandbox: same gdbus process, the rig's bus, and nothing real to fall back on."""
        path = self.folder / f"screenshot-{self.kind}.sh"
        env = {**os.environ, "MAGPIE_SHOT": "gtk" if self.kind == "old" else "qml", **self.more}
        head = "#!/bin/sh\n" + "".join(f"export {k}={shlex.quote(env[k])}\n" for k in (*ENV, "MAGPIE_SHOT", "MAGPIE_WINDOW") if k in env)
        if self.kind == "old":
            real = Path.home() / ".config/hypr/screenshot.sh"
            if real.is_file():
                body = real.read_text().replace("#!/bin/sh\n", "").replace('"$HOME/.local/bin/magpie"', f'echo fallback-old >> "{os.environ["RIG_CALLS"]}"; false')
                assert "$HOME/.local/bin" not in body
            else:
                body = ('gdbus call --session --dest dev.omega.Magpie --object-path /dev/omega/Magpie '
                        '--method org.gtk.Actions.Activate shot "[<\'$1\'>]" \'{}\' >/dev/null 2>&1\n')
        else:
            body = ('mode="${1:-region}"; press="${2:-}"\n'
                    f'gdbus call --session --dest {self.name} --object-path /dev/omega/MagpieShot --method dev.omega.MagpieShot.Shoot "$mode" "$press" '
                    '>/dev/null 2>&1 \\\n    || exec python3 -m magpie shot "$mode" "$press"\n')
        path.write_text(head + body)
        path.chmod(0o755)
        return path

    def unbind(self) -> None:
        hyprctl("eval", " ".join(f'hl.unbind("{key}")' for key in BINDS.values()))

    def bind(self) -> "Under":
        script = self.script()
        self.unbind()
        base = int(time.time() * 10) % 10_000_000        # press numbers that no earlier run has used
        lines = [f"rig_press = {base}"]
        for mode, key in BINDS.items():
            if self.kind == "old":
                lines.append(f'hl.bind("{key}", hl.dsp.exec_cmd([[{script} {mode}]]))')
            else:
                lines.append(f'hl.bind("{key}", function() rig_press = rig_press + 1; '
                             f'hl.dispatch(hl.dsp.event("magpie-shot," .. rig_press .. ",{mode}")); '
                             f'hl.dispatch(hl.dsp.exec_cmd([[{script} {mode} ]] .. rig_press)) end)')
        said = hyprctl("eval", " ".join(lines))
        assert said.strip() == "ok", f"binds: {said}"
        return self

    # -- between two runs ----------------------------------------------------------------------------

    def close(self, hand: Hand) -> None:
        """Whatever is open, Esc ends it; then nothing of the tool may be on the screen."""
        for _ in range(3):
            if not wait(lambda: not tool_surfaces(), 0.4):
                hand.do(Hand.tap("Esc"))
        time.sleep(0.2)


def tidy() -> None:
    """The wl-copy that saving left serving, and pictures of earlier runs."""
    subprocess.run(["wl-copy", "--clear"], timeout=5, capture_output=True)
    shutil.rmtree(os.environ["RIG_SHOTS"], ignore_errors=True)
    os.makedirs(os.environ["RIG_SHOTS"], exist_ok=True)


if __name__ == "__main__":                               # a quick look: drive.py old|new
    from stopwatch import Hand

    under = Under(sys.argv[1] if len(sys.argv) > 1 else "old").start().bind()
    hand = Hand()
    hand.do(Hand.move(600, 400))
    press(hand, "region")
    time.sleep(0.6)
    print("surfaces", tool_surfaces())
    grim(f"{os.environ['RIG_OUT']}/drive-choose.png")
    hand.do(*Hand.path((500, 250), (500, 250), 4), "s 50", "d", *Hand.path((500, 250), (1300, 600), 200), "s 100", "u")
    time.sleep(0.8)
    print("surfaces", tool_surfaces())
    grim(f"{os.environ['RIG_OUT']}/drive-edit.png")
    before = shots()
    hand.do(Hand.tap("Return"))
    print("saved", new_shot(before))
    under.stop()
