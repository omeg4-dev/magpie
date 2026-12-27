"""The process: hidden surfaces that wait for a key. How it hears, how it starts, and what it does when the graphics card is gone.

The key reaches it as an event on Hyprland's socket, which costs no process at all; the bus is the way for everything else, and
the second way for the key. Losing the card is handled as in the clipboard window: the process becomes the same one in software.
"""

from __future__ import annotations

import ctypes
import json
import os
import signal
import socket
import sys
import time
from pathlib import Path

from PySide6 import QtCore, QtDBus, QtGui, QtQml  # noqa: E402

from ..window.app import AGAIN_MS, DONE, SOFTWARE, Ear, Relay, lean  # sets Qt's environment, so it comes first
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
REST_MS = 10_000                                 # this long after the last screenshot, memory goes back


def frugal() -> None:
    """Pictures of a whole monitor come and go here, on several threads. Left alone, malloc learns to keep blocks of that size
    in one heap per thread, and the process stays hundreds of megabytes big. Blocks of that size are mapped and unmapped instead;
    the pieces of a mark, made anew in every frame of a drag, stay below the limit, because fresh pages cost a millisecond."""
    try:
        libc = ctypes.CDLL(None)
        libc.mallopt(-3, 8_000_000)              # M_MMAP_THRESHOLD, just under 1920x1080x4; it also stops moving
        libc.mallopt(-8, 4)                      # M_ARENA_MAX
    except (OSError, AttributeError):
        pass


class Desk(QtCore.QObject):
    """Listens to Hyprland: `custom>>magpie-shot,<number of the press>,<mode>`."""

    pressed = QtCore.Signal(str, str)

    def __init__(self) -> None:
        super().__init__()
        self.sock, self.notifier, self.rest = None, None, b""
        self.again = QtCore.QTimer(self, singleShot=True, interval=500)
        self.again.timeout.connect(self.connect_)
        self.connect_()

    def _drop(self) -> None:
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.sock is not None:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _candidates(self, runtime: str) -> list[str]:
        found: list[str] = []
        sig = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE")
        if sig:
            found.append(sig)
        display = os.path.basename(os.environ.get("WAYLAND_DISPLAY", ""))
        hypr_dir = Path(runtime) / "hypr"
        if display and hypr_dir.is_dir():
            matched = []
            for entry in hypr_dir.iterdir():
                if entry.name == sig or not entry.is_dir():
                    continue
                lock = entry / "hyprland.lock"
                try:
                    lines = lock.read_text().splitlines()
                except OSError:
                    continue
                if len(lines) >= 2 and lines[1].strip() == display and (entry / ".socket2.sock").exists():
                    try:
                        matched.append((lock.stat().st_mtime, entry.name))
                    except OSError:
                        matched.append((0.0, entry.name))
            for _mtime, name in sorted(matched, reverse=True):
                found.append(name)
        return found

    def connect_(self) -> None:
        self._drop()
        runtime = os.environ.get("XDG_RUNTIME_DIR")
        if not runtime:
            return
        for sig in self._candidates(runtime):
            sock = None
            try:
                sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                sock.connect(f"{runtime}/hypr/{sig}/.socket2.sock")
                sock.setblocking(False)
            except OSError:
                if sock is not None:
                    sock.close()
                continue
            self.sock = sock
            if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") != sig and (Path(runtime) / "hypr" / sig / ".socket.sock").exists():
                os.environ["HYPRLAND_INSTANCE_SIGNATURE"] = sig
            self.rest = b""
            self.notifier = QtCore.QSocketNotifier(self.sock.fileno(), QtCore.QSocketNotifier.Type.Read, self)
            self.notifier.activated.connect(self._read)
            return
        self.again.start()

    def _read(self, *_args) -> None:
        if self.sock is None:
            return
        try:
            part = self.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            part = b""
        if not part:
            self._drop()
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

    @QtCore.Slot(result=str)
    def State(self) -> str:
        """How the process is, as JSON. It grabs nothing, shows nothing and is no key press."""
        return json.dumps(self.program.state())


class Program:
    door_kind = Door                                 # the tests bring one that also answers questions

    def __init__(self, source=None) -> None:
        frugal()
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
        self._falling = False
        self.snap.phaseChanged.connect(lambda: self.tools.screen(self.snap.phase))
        self._rest = QtCore.QTimer(singleShot=True, interval=REST_MS)
        self._rest.timeout.connect(self.rest)
        self.snap.phaseChanged.connect(lambda: self._rest.start() if self.snap.phase == "idle" else self._rest.stop())
        self.snap.build(QML, self.choose, self.board, self.tools, self.finish)
        self.snap.nothing_drawn = lambda: self.fall("nothing was drawn")
        self.snap.scene_error = self.fall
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

    def state(self) -> dict:
        source, desk = self.snap.source, self.desk
        loading = getattr(source, "_warming", None)
        warm = (self.snap.warmed() and not (loading and loading.is_alive())
                and not self.finish._warming.isActive() and not self.finish._cooling.isActive())
        return {"phase": self.snap.phase, "warm": warm, "events": bool(desk.notifier and desk.notifier.isEnabled()),
                "capture": "quick" if getattr(source, "lib", None) else "grim",
                "monitors": [stage.name for stage in self.snap.stages], "pid": os.getpid()}

    # -- while nobody is looking -----------------------------------------------------------------------------

    def rest(self) -> None:
        """Takes a few milliseconds, once, long after the last key; the next press does not wait for any of it."""
        if self.snap.phase != "idle" or self.finish.busy() or (self.finish.card is not None and self.finish.card.up):
            self._rest.start()
            return
        rest = getattr(self.snap.source, "rest", None)
        if rest is not None:
            rest()
        for stage in self.snap.stages:
            stage.win.releaseResources()
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (OSError, AttributeError):
            pass

    # -- the graphics card -----------------------------------------------------------------------------------

    def fall(self, why: str) -> None:
        if SOFTWARE or self._falling:
            return
        self._falling = True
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
        self.finish.wait()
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
