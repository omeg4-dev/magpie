"""The window as it ships, plus a door that answers any question about it. Only ever started by desk.py, on its own bus.

The question is code. That is why this is here and not in the program: nothing that is installed can evaluate anything.
"""
import base64
import json
import os
import sys
import time
from pathlib import Path

assert os.environ.get("MAGPIE_CONFIG") and os.environ.get("MAGPIE_BUS", "").endswith("Test"), "only for desk.py"
HERE = Path(__file__).resolve()
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2] / "src")]

from magpie.window import app, client  # noqa: E402

import probe  # noqa: E402
from PySide6 import QtCore, QtGui  # noqa: E402


@QtCore.ClassInfo({"D-Bus Interface": client.NAME})
class TestDoor(QtCore.QObject):                     # Qt finds no slots of a class that is derived from another door
    def __init__(self, window) -> None:
        super().__init__()
        self.window = window

    @QtCore.Slot(str)
    def View(self, mode: str) -> None:
        self.window.open(mode if mode in app.MODES else "clipboard")

    @QtCore.Slot(str, result=str)
    def Probe(self, code: str) -> str:
        try:
            return json.dumps(eval(base64.b64decode(code), {**vars(probe), "w": self.window, "ui": self.window.ui, "QtCore": QtCore, "QtGui": QtGui, "time": time}), default=str)  # noqa: S307
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})


app.Window.door_kind = TestDoor
client.command = lambda *args: [sys.executable, str(HERE), *args]      # it replaces itself when the graphics card is lost
sys.exit(app.main(sys.argv[2:]))
