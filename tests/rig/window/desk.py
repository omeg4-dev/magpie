"""Drives the window from inside its own process, in the nested Hyprland: a script is a generator that yields seconds.

    from desk import run          def script(w): yield 0.5; …          run(script)

Everything goes through the same doors the keys and the bus use. Frames are timed on the thread that draws: "work" is from
the first code of a frame to its last drawing command, "interval" from one swap to the next.
"""

from __future__ import annotations

import faulthandler
import json
import os
import subprocess
import sys
import time

assert os.environ.get("MAGPIE_CONFIG") and os.environ.get("RIG_OUT"), "start me with run.sh"
os.environ["MAGPIE_WINDOW"] = "qml"
faulthandler.dump_traceback_later(float(os.environ.get("RIG_LIMIT", "75")), exit=True)      # a hang says where
OUT, now = os.environ["RIG_OUT"], time.perf_counter

from magpie.window import app as program  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml  # noqa: E402

DIRECT = QtCore.Qt.ConnectionType.DirectConnection


class Frames:
    def __init__(self, win) -> None:
        self.work, self.swaps, self._from = [], [], 0.0
        win.afterAnimating.connect(self._begin)                 # before every other slot, on the window's own thread
        win.afterRendering.connect(self._end, DIRECT)
        win.frameSwapped.connect(lambda: self.swaps.append(now()), DIRECT)

    def _begin(self) -> None:
        self._from = now()

    def _end(self) -> None:
        self.work.append((now() - self._from) * 1000)

    def reset(self) -> None:
        self.work.clear()
        self.swaps.clear()

    def intervals(self) -> list[float]:
        return [(b - a) * 1000 for a, b in zip(self.swaps, self.swaps[1:])]


def keys(w, *names: str) -> None:
    """Into this window object only, never through the compositor."""
    K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
    for name in names:
        *mods, key = name.split("+")
        held = M.NoModifier
        for mod in mods:
            held |= getattr(M, mod + "Modifier")
        for kind in (QtCore.QEvent.Type.KeyPress, QtCore.QEvent.Type.KeyRelease):
            code = getattr(K, "Key_" + key)
            text = "" if held or code >= K.Key_Escape else " " if key == "Space" else key.lower()
            QtCore.QCoreApplication.postEvent(w.win, QtGui.QKeyEvent(kind, code, held, text))


DESKTOP = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    width: 2048; height: 1152; visible: true; color: "#3a4a52"
    LayerShell.Window.scope: "desktop"
    LayerShell.Window.layer: LayerShell.Window.LayerBackground
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
}
"""


def ground(w) -> None:
    """A coloured desktop. The nested Hyprland draws none, and a shadow on black cannot be seen."""
    component = QtQml.QQmlComponent(w.engine)
    component.setData(DESKTOP, QtCore.QUrl())
    w.desktop = component.create()


def grab(name: str) -> str:
    path = f"{OUT}/{name}.png"
    subprocess.run(["grim", path], check=True)
    return path


def say(**what) -> None:
    print(json.dumps(what), flush=True)


def run(script) -> None:
    program.lean()
    w = program.Window()
    w.frames_seen = Frames(w.win)
    steps = script(w)

    clock = QtCore.QTimer(singleShot=True, timerType=QtCore.Qt.TimerType.PreciseTimer)

    def step() -> None:
        try:
            clock.start(round((next(steps) or 0) * 1000))
        except StopIteration:
            finish(0)
            return
        except BaseException:
            import traceback

            traceback.print_exc()
            finish(1)

    def finish(code: int) -> None:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)

    QtCore.QTimer.singleShot(0, w.warm)
    clock.timeout.connect(step)
    clock.start(3000)                                   # warmed up, and every tab prepared
    sys.excepthook = lambda *what: (sys.__excepthook__(*what), finish(1))     # an error in a slot is an error
    w.app.exec()
