"""The process: hidden surfaces that wait for a key. How it hears, how it starts, and what it does when the graphics card is gone.

The key reaches it as an event on Hyprland's socket, which costs no process at all; the bus is the way for everything else, and
the second way for the key. Losing the card is handled as in the clipboard window: the process becomes the same one in software.
"""

from __future__ import annotations

import os
import signal
import socket
import sys
import time
from pathlib import Path

from ..window.app import AGAIN_MS, DONE, SOFTWARE, Ear, Relay, lean  # sets Qt's environment, so it comes first
from PySide6 import QtCore, QtDBus, QtGui, QtQml  # noqa: E402

from ..window.client import clean, command
from . import client
from .board import Board
from .choose import Choose
from .conductor import Conductor
from .dress import Look
from .finish import Finish
from .provider import Provider
from .tools import Tools

QML = Path(__file__).with_name("qml")
EVENT = b"custom>>magpie-shot,"


class Desk(QtCore.QObject):
    """Listens to Hyprland: `custom>>magpie-shot,<number of the press>,<mode>`."""

    pressed = QtCore.Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.sock, self.notifier, self.rest = None, None, b""
        self.again = QtCore.QTimer(self, singleShot=True, interval=1000)
        self.again.timeout.connect(self.connect_)
        self.connect_()

    def connect_(self) -> None:
        signature, runtime = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"), os.environ.get("XDG_RUNTIME_DIR")
        if not signature or not runtime:
            return
        try:
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.connect(f"{runtime}/hypr/{signature}/.socket2.sock")
            self.sock.setblocking(False)
        except OSError:
            self.again.start()
            return
        self.rest = b""
        self.notifier = QtCore.QSocketNotifier(self.sock.fileno(), QtCore.QSocketNotifier.Type.Read, self)
        self.notifier.activated.connect(self._read)

    def _read(self, *_args) -> None:
        try:
            part = self.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            part = b""
        if not part:
            self.notifier.setEnabled(False)
            self.sock.close()
            self.again.start()
            return
        *lines, self.rest = (self.rest + part).split(b"\n")
        for line in lines:
            if line.startswith(EVENT):
                press, _, mode = line[len(EVENT):].decode(errors="replace").partition(",")
                self.pressed.emit(mode.strip(), press.strip())


@QtCore.ClassInfo({"D-Bus Interface": client.NAME})
class Door(QtCore.QObject):
    def __init__(self, program: "Program") -> None:
        super().__init__()
        self.program = program

    @QtCore.Slot(str, str)
    def Shoot(self, mode: str, press: str) -> None:
        # Answer first: a key press must not wait for the picture, and `gdbus` waits for the answer.
        QtCore.QTimer.singleShot(0, lambda: self.program.snap.trigger(mode, press))


class Program:
    door_kind = Door                                 # the tests bring one that also answers questions

    def __init__(self, source=None) -> None:
        self.app = QtGui.QGuiApplication(["magpie"])
        self.app.setDesktopFileName("magpie")
        self.app.setQuitOnLastWindowClosed(False)
        self.relay = Relay()
        self.relay.call.connect(lambda f: f(), QtCore.Qt.ConnectionType.QueuedConnection)
        self.ear = None if SOFTWARE else Ear(lambda message: self.relay.call.emit(lambda: self.fall(message)))
        self.provider, self.look, self.engine = Provider(), Look(), QtQml.QQmlEngine()
        self.engine.addImageProvider("magpie", self.provider)
        self.snap = Conductor(self.app, self.engine, self.provider, self.look, source)
        self.choose = Choose(self.provider, self.look)
        self.board = Board(self.provider, self.look)
        self.tools = Tools(self.board, self.provider, self.look)
        self.finish = Finish(self.engine, self.provider, self.look)
        root = self.engine.rootContext()
        for name, thing in (("ui", self.look), ("snap", self.snap), ("choose", self.choose), ("board", self.board), ("tools", self.tools), ("finish", self.finish)):
            root.setContextProperty(name, thing)
        self.snap.build(QML, self.choose, self.board, self.tools, self.finish)
        self.snap.nothing_drawn = lambda: self.fall("nothing was drawn")
        for stage in self.snap.stages:
            stage.win.sceneGraphError.connect(lambda _e, message: self.fall(message))
        self.desk = Desk()
        self.desk.pressed.connect(self.snap.trigger)
        self.again = QtCore.QTimer(singleShot=True, interval=AGAIN_MS)
        self.again.timeout.connect(self._try_card)
        if SOFTWARE:
            self.again.start()

    # -- the bus -------------------------------------------------------------------------------------------

    def answer_the_door(self) -> bool:
        name = client.bus_name()
        if name is None:
            return True
        self.door, self.bus = self.door_kind(self), QtDBus.QDBusConnection.sessionBus()
        self.bus.registerObject(client.PATH, self.door, QtDBus.QDBusConnection.RegisterOption.ExportAllSlots)
        for _ in range(40):                          # the one this process was a moment ago may not have hung up yet
            if self.bus.registerService(name):
                return True
            time.sleep(0.05)
        return False

    # -- the graphics card -----------------------------------------------------------------------------------

    def fall(self, why: str) -> None:
        if SOFTWARE:
            return
        print(f"magpie shot: the graphics card is gone ({why.strip()}), going on in software", file=sys.stderr, flush=True)
        # What was on the screen is lost with the card. The key was pressed for a picture, so there will be one.
        busy = self.snap.phase in ("grab", "choose", "edit")
        self._become({"MAGPIE_SOFTWARE": "1", **({"MAGPIE_SHOOT": self.snap.mode} if busy else {})})

    def _try_card(self) -> None:
        if self.snap.phase != "idle" or self.finish.busy():
            self.again.start(60_000)
            return
        self._become({})

    def _become(self, more: dict[str, str]) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ("MAGPIE_SOFTWARE", "MAGPIE_SHOOT", "QT_QUICK_BACKEND", "QSG_RHI_BACKEND")}
        if self.ear:
            self.ear.leave()
        os.execve(sys.executable, command(*(sys.argv[1:] or ["snap"])), {**clean(env), **more})


def main(_argv: list[str]) -> int:
    if client.setting() != "qml":
        print("magpie: the config asks for the old screenshot tool", file=sys.stderr)
        return DONE
    lean()
    sys.setswitchinterval(0.0005)
    form = QtGui.QSurfaceFormat.defaultFormat()
    form.setOption(QtGui.QSurfaceFormat.FormatOption.ResetNotification)
    QtGui.QSurfaceFormat.setDefaultFormat(form)
    program = Program()
    if not program.answer_the_door():
        print("magpie: another screenshot tool has the name already", file=sys.stderr)
        return DONE
    asked = os.environ.pop("MAGPIE_SHOOT", "")
    QtCore.QTimer.singleShot(0, (lambda: program.snap.trigger(asked, "")) if asked else program.snap.warm)
    signals, wake = socket.socketpair()              # Python handles signals only while it runs; this wakes it up
    wake.setblocking(False)
    signals.setblocking(False)
    signal.set_wakeup_fd(wake.fileno())
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda *_: program.app.exit(0))
    waker = QtCore.QSocketNotifier(signals.fileno(), QtCore.QSocketNotifier.Type.Read)
    waker.activated.connect(lambda *_: signals.recv(64))
    code = program.app.exec()
    program.finish.wait()                            # a picture may still be on its way to the disk
    if program.ear:
        program.ear.leave()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
