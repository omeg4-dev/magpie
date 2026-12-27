"""Builds stopwatch.c and speaks to it: the hands, the eye and the clipboard ear of the rig, all on CLOCK_MONOTONIC.

`time.monotonic()` of any process here is the same clock, so what a test window logs can be set against what was sent.
"""

from __future__ import annotations

import ctypes
import json
import os
import queue
import signal
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
XML = {"keyboard": HERE / "virtual-keyboard.xml", "screencopy": HERE / "screencopy.xml", "data": HERE / "data-control.xml",
       "pointer": HERE.parent / "window" / "input" / "virtual-pointer.xml"}

#: evdev key codes of the German layout (z and y swapped against the US one).
KEYS = {"Esc": 1, "Return": 28, "Ctrl": 29, "Shift": 42, "Alt": 56, "Space": 57, "Super": 125, "Print": 99, "Delete": 111, "Backspace": 14,
        "Tab": 15, "Left": 105, "Right": 106, "Up": 103, "Down": 108, **{c: n for n, c in enumerate("qwertzuiop", 16)},
        **{c: n for n, c in enumerate("asdfghjkl", 30)}, **{c: n for n, c in enumerate("yxcvbnm", 44)}, **{c: n for n, c in enumerate("1234567890", 2)}}


def tied() -> None:
    """For `preexec_fn`: a child of the rig dies with the script that started it, also when that one crashes. An orphan would hold
    the script's pipe open for ever."""
    ctypes.CDLL(None).prctl(1, signal.SIGKILL)             # PR_SET_PDEATHSIG


def clock() -> float:
    """CLOCK_MONOTONIC in ms."""
    return time.monotonic() * 1000


def build() -> Path:
    out = Path(os.environ["RIG_OUT"]).parent / "stopwatch"
    tool = out / "stopwatch"
    sources = [HERE / "stopwatch.c", *XML.values()]
    if tool.exists() and tool.stat().st_mtime > max(s.stat().st_mtime for s in sources):
        return tool
    out.mkdir(parents=True, exist_ok=True)
    code = []
    for name, xml in XML.items():
        subprocess.run(["wayland-scanner", "client-header", xml, out / f"{name}-client.h"], check=True)
        subprocess.run(["wayland-scanner", "private-code", xml, out / f"{name}-code.c"], check=True)
        code.append(out / f"{name}-code.c")
    subprocess.run(["cc", "-O3", "-march=native", "-Wall", "-Wno-unused-parameter", f"-I{out}", "-o", tool, HERE / "stopwatch.c", *code, "-lwayland-client", "-lxkbcommon"], check=True)
    return tool


def _env() -> dict:
    return {k: v for k, v in os.environ.items() if k != "LD_PRELOAD"}


def monitors() -> list[dict]:
    """The nested session's monitors, with their logical size. Refuses any other session."""
    found = json.loads(subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, check=True).stdout)
    assert found and all(m["name"][:1] == "R" and m["name"][1:].isdigit() for m in found), "not the nested session"
    for m in found:
        m["lw"], m["lh"] = m["width"] / m["scale"], m["height"] / m["scale"]
    return sorted(found, key=lambda m: m["name"])


class _Reader:
    """A child whose lines are read by a thread, so that neither side ever waits on a full pipe."""

    def __init__(self, args: list) -> None:
        self.p = subprocess.Popen([build(), *map(str, args)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=_env(), preexec_fn=tied)
        self.lines: queue.Queue = queue.Queue()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def _read(self) -> None:
        for line in self.p.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)

    def line(self, timeout: float = 5) -> str | None:
        try:
            got = self.lines.get(timeout=timeout)
        except queue.Empty:
            return None
        return got

    def stop(self) -> None:
        if self.p.poll() is None:
            self.p.terminate()
            self.p.wait(timeout=5)


@dataclass
class Sent:
    at: float
    what: str


class Hand(_Reader):
    """Pointer and keyboard. Positions are logical pixels of the whole desktop."""

    def __init__(self) -> None:
        screens = monitors()
        w = max(m["x"] + m["lw"] for m in screens)
        h = max(m["y"] + m["lh"] for m in screens)
        super().__init__(["hand", round(w), round(h)])
        assert self.line() == "ready", "no virtual keyboard or pointer here"
        self.owed = 0

    def send(self, *commands: str) -> None:
        """Start these and return at once."""
        self.owed += len(commands)
        self.p.stdin.write("".join(c + "\n" for c in commands))
        self.p.stdin.flush()

    def done(self, timeout: float = 30) -> list[Sent]:
        """Wait for everything sent so far: when each went out."""
        out = []
        while self.owed:
            got = self.line(timeout)
            assert got is not None, "the hand is gone"
            at, _, what = got.partition(" ")
            out.append(Sent(float(at), what))
            self.owed -= 1
        return out

    def do(self, *commands: str) -> list[Sent]:
        self.send(*commands)
        return self.done()

    # -- words -------------------------------------------------------------------------

    @staticmethod
    def move(x, y) -> str:
        return f"m {x:.3f} {y:.3f}"

    @staticmethod
    def down(name: str) -> str:
        return f"k {KEYS[name]} 1"

    @staticmethod
    def up(name: str) -> str:
        return f"k {KEYS[name]} 0"

    @staticmethod
    def tap(name: str) -> str:
        return f"t {KEYS[name]}"

    @staticmethod
    def chord(chord: str) -> list[str]:
        """"Ctrl+Print": all down in order, all up backwards."""
        names = chord.split("+")
        return [Hand.down(n) for n in names] + [Hand.up(n) for n in reversed(names)]

    @staticmethod
    def path(a, b, ms: float = 200, step: float = 2.0, ease: bool = False) -> list[str]:
        """Motion from a to b, one event every `step` ms, the last one exactly on b."""
        n = max(1, round(ms / step))
        out = []
        for i in range(1, n + 1):
            t = i / n
            if ease:
                t = t * t * (3 - 2 * t)
            out += [f"s {step}", Hand.move(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)]
        return out


@dataclass
class Look:
    at: float        # when the compositor drew it
    here: float      # when it was in our hands
    changed: int
    unlike: int      # pixels unlike the first one
    bar: float
    colours: list


class Eye(_Reader):
    """Frames of a region of one monitor (logical, local to it) for `seconds`, while something in it is drawn."""

    def __init__(self, output: str, box, seconds: float, bar: float | None = None, dump=None, points=()) -> None:
        args = ["eye", output, seconds, *(round(v) for v in box)]
        if bar is not None:
            args += ["--bar", round(bar)]
        if dump:
            args += ["--dump", dump[0], dump[1]]
        for x, y in points:
            args += [round(x), round(y)]
        super().__init__(args)
        self.seen: list[Look] = []
        first = self.line()
        assert first is not None, "the eye sees nothing"
        self.first = self._parse(first)
        self.seen.append(self.first)
        said = self.line()
        assert said and said.startswith("ready"), said
        self.size = tuple(int(v) for v in said.split()[1].split("x"))

    @staticmethod
    def _parse(line: str) -> Look:
        p = line.split()
        return Look(float(p[0]), float(p[1]), int(p[2]), int(p[3]), float(p[4]), p[5:])

    def frames(self) -> list[Look]:
        """Everything seen so far; ends the watching."""
        self.stop()
        self.thread.join(timeout=5)
        while not self.lines.empty():
            got = self.lines.get()
            if got and len(got.split()) >= 5:
                self.seen.append(self._parse(got))
        return self.seen


@dataclass
class Clip:
    offered: float
    read: float
    size: int
    w: int
    h: int
    whole: bool


class Board(_Reader):
    """Hears of every new picture in the clipboard and reads all of it."""

    def __init__(self) -> None:
        super().__init__(["clip"])
        assert self.line() == "ready", "no data control here"

    def next(self, timeout: float = 5) -> Clip | None:
        got = self.line(timeout)
        if got is None:
            return None
        p = got.split()
        return Clip(float(p[0]), float(p[1]), int(p[2]), int(p[3]), int(p[4]), p[5] == "1")
