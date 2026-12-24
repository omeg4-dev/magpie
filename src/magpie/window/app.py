"""The process: one layer surface that waits, hidden, for Super+V.

It draws with the graphics card, because a wall of pictures at 180 frames a second is too much for the processor. A game
that fills the graphics memory can take that away at any time, so there are three ways to notice (Qt says so, the scene
graph says so, or nothing was drawn) and one answer: this process replaces itself with one that draws in software and shows
the same thing again. Half an hour later, hidden, it tries the card again.
"""

from __future__ import annotations

import ctypes
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

SOFTWARE = os.environ.get("MAGPIE_SOFTWARE") == "1"
# Everything here has its own look; the desktop's widget theme would only cost memory and time.
for _name in ("QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE", "QT_WAYLAND_SHELL_INTEGRATION"):
    os.environ.pop(_name, None)
os.environ.setdefault("QT_QPA_PLATFORM", "wayland")
os.environ.setdefault("QT_FORCE_STDERR_LOGGING", "1")
os.environ["QT_QUICK_BACKEND" if SOFTWARE else "QSG_RHI_BACKEND"] = "software" if SOFTWARE else "opengl"

from PySide6 import QtCore, QtDBus, QtGui, QtQml, QtQuick  # noqa: E402

from .. import palette, paste, sounds  # noqa: E402
from ..config import load  # noqa: E402
from ..store import Store  # noqa: E402
from . import client, drag, frame, paint  # noqa: E402
from .bridge import Bridge, Hands  # noqa: E402
from .shelf import MODES  # noqa: E402

QML = Path(__file__).with_name("qml")
DONE = 75                       # "do not start me again": the old window is asked for, or another one is there
AGAIN_MS = 30 * 60_000
#: What Qt prints when the graphics card is gone, or was never there.
LOST = ("Context is lost", "Failed to make context current", "device lost", "Failed to create RHI", "Failed to create context", "Failed to create temporary context",
        "Failed to initialize graphics")


def hyprland(command: str):
    """Ask Hyprland over its socket. A process for hyprctl would cost more than the whole opening."""
    signature, runtime = os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"), os.environ.get("XDG_RUNTIME_DIR")
    if not signature or not runtime:
        return None
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(0.5)
            s.connect(f"{runtime}/hypr/{signature}/.socket.sock")
            s.sendall(f"j/{command}".encode())
            data = b""
            while part := s.recv(65536):
                data += part
        return json.loads(data)
    except (OSError, ValueError):
        return None


def animations_on() -> bool:
    if os.environ.get("MAGPIE_REDUCED_MOTION") == "1":
        return False
    option = hyprland("getoption animations:enabled")
    return bool(option.get("bool", option.get("int", 1))) if isinstance(option, dict) else True


class Relay(QtCore.QObject):
    """Queued signals. A window that is hidden waits for the thread that draws, and that one may want Python: hidden from
    Python, with its lock held, both would wait for ever. So `show` and `hide` go straight to Qt's own, out of its loop."""

    call = QtCore.Signal(object)                    # from any thread into Qt's
    show = QtCore.Signal()
    hide = QtCore.Signal()


class Ear:
    """Reads what Qt prints, passes it on, and knows the words that mean the graphics card is gone.

    A message handler would be the obvious way, and it would run Python on the thread that draws; see Relay.
    """

    def __init__(self, heard) -> None:
        self.heard, self.old = heard, os.dup(2)
        out, into = os.pipe()
        os.dup2(into, 2)
        os.close(into)
        threading.Thread(target=self._listen, args=(out,), daemon=True, name="ear").start()

    def _listen(self, out: int) -> None:
        with open(out, "rb", buffering=0) as pipe:
            rest = b""
            while part := pipe.read(4096):
                os.write(self.old, part)
                *lines, rest = (rest + part).split(b"\n")
                for line in lines:
                    if any(sign.encode() in line for sign in LOST):
                        self.heard(line.decode(errors="replace"))

    def leave(self) -> None:
        """Before this process ends or becomes another one: the pipe dies with it."""
        sys.stderr.flush()
        time.sleep(0.01)
        os.dup2(self.old, 2)


@QtCore.ClassInfo({"D-Bus Interface": client.NAME})
class Door(QtCore.QObject):
    def __init__(self, window: "Window") -> None:
        super().__init__()
        self.window = window

    @QtCore.Slot(str)
    def View(self, mode: str) -> None:
        self.window.open(mode if mode in MODES else "clipboard")


class Window(Hands):
    door_kind = Door                                 # the tests bring one that also answers questions

    def __init__(self, once: str = "") -> None:
        self.app = QtGui.QGuiApplication(["magpie"])
        self.app.setDesktopFileName("magpie")
        self.app.setQuitOnLastWindowClosed(False)
        self.once = once
        self.relay = Relay()
        self.ear: Ear | None = None
        self.screen: QtGui.QScreen = self.app.primaryScreen()    # where it was put; the window itself may still name the last one
        self.up = False                              # on the screen, or on its way there
        self.relay.call.connect(lambda f: f(), QtCore.Qt.ConnectionType.QueuedConnection)
        self.store = Store(load().store)
        self.ui = Bridge(self.store, self)
        self.ui.put(shown=False, settled=False)
        self.player = sounds.find_player()
        self.where = Path(os.environ.get("MAGPIE_PALETTE") or palette.WHERE)
        self.ui.dress(palette.read(self.where))
        self.engine = QtQml.QQmlApplicationEngine()
        self.engine.addImageProvider("magpie", self.ui.pictures.provider)
        self.engine.rootContext().setContextProperty("ui", self.ui)
        self.engine.load(QtCore.QUrl.fromLocalFile(str(QML / "Shell.qml")))
        if not self.engine.rootObjects():
            raise RuntimeError("Shell.qml did not load")
        self.win: QtQuick.QQuickWindow = self.engine.rootObjects()[0]
        self.relay.show.connect(self.win.show, QtCore.Qt.ConnectionType.QueuedConnection)
        self.relay.hide.connect(self.win.hide, QtCore.Qt.ConnectionType.QueuedConnection)
        self.win.setPersistentGraphics(True)
        self.win.setPersistentSceneGraph(True)
        self.panel = self.win.findChild(QtCore.QObject, "panel")
        self.panel.widthChanged.connect(self._mask)
        self.ui.modeChanged.connect(self._mask)
        self.ui.bigChanged.connect(self._mask)
        self.catchers: list[QtQuick.QQuickWindow] = []
        self.pops: list[QtQuick.QQuickWindow] = []
        self.catcher = QtQml.QQmlComponent(self.engine, QtCore.QUrl.fromLocalFile(str(QML / "Catcher.qml")))
        self.pop = QtQml.QQmlComponent(self.engine, QtCore.QUrl.fromLocalFile(str(QML / "Pop.qml")))
        self.is_open = self.dragging = self.leaving = self._asked_again = False
        self.frames = self.seen_frames = 0
        self.scales: dict[str, float] = {}
        self._shrink = QtCore.QTimer(singleShot=True, interval=240, timeout=lambda: self._mask(True))
        self._settle = QtCore.QTimer(singleShot=True, interval=140, timeout=self._settled)
        self._dead = QtCore.QTimer(singleShot=True, interval=700, timeout=self._nothing_drawn)
        self._prepare = QtCore.QTimer(singleShot=True, interval=500, timeout=self._prepare_next)
        self._ahead, self._ready_for = None, ()
        self._again = QtCore.QTimer(singleShot=True, interval=AGAIN_MS, timeout=self._try_card)
        self._listen_to_card()
        self._watch()
        self.app.screenRemoved.connect(self._screen_gone)
        if SOFTWARE:
            self._again.start()

    # -- opening and closing ---------------------------------------------------------------------------

    def open(self, mode: str = "clipboard", keep: dict | None = None) -> None:
        self._end_drag()
        self._prepare.stop()
        if self._ahead is not None:
            self._ahead, self._ready_for = None, ()
            self._prepare.setInterval(500)
        self.ui.refresh()
        self.ui.put(settled=False, motion=animations_on())
        if self.ui.toast:
            self.ui.say("")
        if self.ui.shelf.query or self.ui.shelf.only:
            self.ui.setQuery("")
            self.ui.setMode(mode) if mode != self.ui.shelf.mode else self.ui._new_list()
        self.ui.setMode(mode)
        self.ui.setBig(False)
        self.ui.select(0)
        self.panel.home()
        if keep:
            self._resume(keep)
        if not self.up:
            self._place()
            self.seen_frames = self.frames
            self._mask(True)
            self.win.setProperty("keys", True)
            self.ui.put(shown=True)
            self._show(True)
            self._asked_again = False
            self._dead.start()
        elif not self.is_open:                       # it was only being warmed up
            self._place()
            self.win.setProperty("keys", True)
            self.ui.put(shown=True)
        self.is_open = True
        self._settle.start()
        if not keep:
            sounds.play("open", self.player)

    def _screen_gone(self, screen: QtGui.QScreen) -> None:
        if self.is_open:
            self.close()
        if screen == self.screen:                    # its object is about to be deleted
            self.screen = self.app.primaryScreen()

    def _show(self, on: bool) -> None:
        if on != self.up:
            self.up = on
            (self.relay.show if on else self.relay.hide).emit()

    def _place(self) -> None:
        """In the middle of the monitor the desktop calls focused."""
        monitors = hyprland("monitors")
        focused = next((m for m in monitors if m.get("focused")), None) if isinstance(monitors, list) else None
        screen = next((s for s in self.app.screens() if focused and s.name() == focused["name"]), None) or self.app.primaryScreen()
        # A screen says "2" where the monitor has 1.25; only the desktop and a window that was drawn there know better.
        dpr = float(focused.get("scale") or 1) if focused else self.scales.get(screen.name(), self.win.devicePixelRatio())
        room = screen.geometry().size()
        self.ui.fit_to((room.width(), room.height()), dpr)
        self.screen = screen
        self.win.resize(self.ui._large[0] + 2 * frame.SHADOW, self.ui._large[1] + 2 * frame.SHADOW)
        self._put_on(self.win, screen)
        self.win.setProperty("leftGap", (room.width() - self.win.width()) // 8 * 4)
        self.win.setProperty("topGap", (room.height() - self.win.height()) // 8 * 4)

    @staticmethod
    def _put_on(window: QtQuick.QQuickWindow, screen: QtGui.QScreen) -> None:
        """A surface keeps the scale of the monitor it was made for, so another monitor gets a new one.
        While it is made, Qt reads the monitor from the window's geometry, not from `screen`."""
        if window.screen() != screen:
            window.destroy()
            window.setScreen(screen)
        window.setPosition(screen.geometry().topLeft())

    def _mask(self, now: bool = False) -> None:
        """Clicks count on the card only. It takes all of its new room at once when it grows, and gives it back when it has shrunk."""
        if self.leaving:
            return
        large = self.panel.property("large")
        if not large and now is not True and self.is_open and self.ui._motion:
            self._shrink.start()
            return
        r = self.panel.property("small")
        x, y, w, h = (0, 0, *self.ui._large) if large else (r.x(), r.y(), r.width(), r.height())
        self.win.setMask(QtGui.QRegion(round(x) + frame.SHADOW, round(y) + frame.SHADOW, round(w), round(h)))

    def _settled(self) -> None:
        """It has arrived: from now on changes may move, and a click beside it closes it."""
        if not self.is_open:
            return
        screen, dpr = self.screen.name(), self.win.devicePixelRatio()
        self.scales[screen] = dpr
        room = self.screen.geometry().size()
        self.ui.fit_to((room.width(), room.height()), dpr)
        self.ui.put(settled=True)
        if self.catchers:
            return
        for screen in self.app.screens():
            catcher = self.catcher.create(self.engine.rootContext())
            if catcher is None:
                print(self.catcher.errorString(), file=sys.stderr)
                return
            catcher.resize(screen.geometry().size())
            self._put_on(catcher, screen)
            catcher.setVisible(True)
            self.catchers.append(catcher)

    def _clear_catchers(self) -> None:
        for catcher in self.catchers:
            catcher.setVisible(False)
            catcher.deleteLater()
        self.catchers = []

    def close(self) -> None:
        if not self.is_open and not self.up:
            return
        self.is_open = False
        self._dead.stop()
        self._settle.stop()
        self._clear_catchers()
        self._show(False)
        self.win.setProperty("keys", False)
        self.ui.put(shown=False, settled=False)
        if self.once:
            QtCore.QTimer.singleShot(400, lambda: self.app.exit(0))
        QtCore.QTimer.singleShot(0, self._rest)

    def _rest(self) -> None:
        """While nobody is looking: back to the top of the clipboard, so the next opening only has to show it."""
        if self.is_open:
            return
        if self.ui.shelf.query or self.ui.shelf.only:
            self.ui.shelf.query, self.ui.shelf.only = "", None
            self.ui.shelf.mode = ""
            self.ui.queryChanged.emit()
        self.ui.setMode("clipboard")
        self.ui.setBig(False)
        self.ui.select(0)
        self.ui.say("")
        self.panel.home()
        self._mask(True)
        self._prepare.start()
        QtCore.QTimer.singleShot(1500, self._give_back)

    def _prepare_next(self) -> None:
        """Each tab once, in pieces, so that changing to it has nothing left to do. Costs nothing when nothing was copied."""
        if self.is_open or self.up:
            return
        if self._ahead is None:
            self.ui.refresh()
            state = (self.ui._data, self.ui._look, self.ui.shelf._seen, self.ui._dpr, self.ui._large)
            if state == self._ready_for:
                return
            self._ready_for, self._ahead = state, ["grid", "screenshots", "clipboard"]
        self.ui.setMode(self._ahead.pop(0))
        if self._ahead:
            self._prepare.start(60)
        else:
            self._ahead = None
            self._prepare.setInterval(500)

    def _give_back(self) -> None:
        if not self.is_open:
            self.ui.pictures.provider.trim(12_000_000)
            try:
                ctypes.CDLL("libc.so.6").malloc_trim(0)
            except OSError:
                pass

    def warm(self) -> None:
        """Draw it once where nobody sees it. The first frame of a surface is what the first opening would pay for."""
        if self.is_open:
            return
        self._place()
        self.win.setMask(QtGui.QRegion(0, 0, 1, 1))
        self._show(True)
        QtCore.QTimer.singleShot(450, self._warmed)

    def _warmed(self) -> None:
        self.scales[self.screen.name()] = self.win.devicePixelRatio()
        if not self.is_open:
            self._show(False)
            self._rest()
        self.ui.pictures.pool.submit(self.ui.pictures.tidy)
        self.ui.pictures.pool.submit(paint.learn)

    # -- the desktop around it ------------------------------------------------------------------------------

    def _watch(self) -> None:
        """The database's log changes on every copy, the palette on every wallpaper. Nothing asks in the meantime."""
        self.copied = QtCore.QTimer(singleShot=True, interval=40, timeout=self._look_again)
        self.dressed = QtCore.QTimer(singleShot=True, interval=80, timeout=self._dress)
        self.eyes = QtCore.QFileSystemWatcher()
        self.eyes.fileChanged.connect(self._stirred)
        self.eyes.directoryChanged.connect(self._stirred)
        self._keep_watching()

    def _keep_watching(self) -> None:
        paths = [self.store.root, self.store.root / "magpie.db-wal", self.where, *(self.where / name for name in palette.FILES)]
        watched = {*self.eyes.files(), *self.eyes.directories()}
        new = [str(p) for p in paths if str(p) not in watched and p.exists()]
        if new:
            self.eyes.addPaths(new)

    def _stirred(self, path: str) -> None:
        (self.dressed if Path(path) == self.where or Path(path).parent == self.where else self.copied).start()

    def _look_again(self) -> None:
        self._keep_watching()
        if self.is_open:
            self.ui.refresh()
        self._prepare.start()                        # hidden: once the writing has stopped, however much there is

    def _dress(self) -> None:
        self._keep_watching()                        # the file was replaced, not written
        self.ui.dress(palette.read(self.where))

    # -- the graphics card ------------------------------------------------------------------------------------

    def _listen_to_card(self) -> None:
        if not SOFTWARE:
            self.ear = Ear(lambda message: self.relay.call.emit(lambda: self.fall(message)))
        self.win.sceneGraphError.connect(lambda _e, message: self.fall(message))
        # Queued: no Python on the thread that draws. It would wait for the interpreter, and in the worst case for ever.
        self.win.frameSwapped.connect(self._swapped, QtCore.Qt.ConnectionType.QueuedConnection)

    def _swapped(self) -> None:
        self.frames += 1

    def _nothing_drawn(self) -> None:
        """A busy computer can keep a frame waiting. So it is asked for once more before the card is given up."""
        if not self.is_open or self.frames != self.seen_frames:
            return
        if not self._asked_again:
            self._asked_again = True
            self.win.requestUpdate()
            self._dead.start()
            return
        self.fall("nothing was drawn")

    def fall(self, why: str) -> None:
        """Become the same window, drawn in software."""
        if SOFTWARE:
            return
        print(f"magpie: the graphics card is gone ({why.strip()}), going on in software", file=sys.stderr, flush=True)
        self._become({"MAGPIE_SOFTWARE": "1"})

    def _try_card(self) -> None:
        if self.is_open or self.pops:
            self._again.start(60_000)
            return
        print("magpie: trying the graphics card again", file=sys.stderr, flush=True)
        self._become({})

    def _become(self, more: dict[str, str]) -> None:
        env = {k: v for k, v in os.environ.items() if k not in ("MAGPIE_SOFTWARE", "MAGPIE_RESUME", "QT_QUICK_BACKEND", "QSG_RHI_BACKEND")}
        if self.is_open:
            s = self.ui.shelf
            more = {**more, "MAGPIE_RESUME": json.dumps({"mode": s.mode, "query": s.query, "only": s.only, "at": s.at, "big": self.ui._big})}
        if self.ear:
            self.ear.leave()
        os.execve(sys.executable, client.command(*sys.argv[1:]) if sys.argv[1:] else client.command("window"), {**env, **more})

    def _resume(self, was: dict) -> None:
        self.ui.setMode(was["mode"])
        self.ui.setQuery(was["query"])
        if was["only"]:
            self.ui.showMonth(*was["only"])
        self.ui.select(int(was["at"]))
        if was["big"]:
            self.ui.setBig(True)

    # -- the actions ----------------------------------------------------------------------------------------------

    def leave(self) -> None:
        self.close()

    def _away(self, work) -> None:
        threading.Thread(target=work, daemon=True).start()

    def copy(self, item) -> None:
        entry = self.store.get(item.id)
        self.close()

        def work():
            if paste.to_clipboard(self.store, entry):
                sounds.play("copy", self.player)

        self._away(work)

    def copy_path(self, item) -> None:
        entry = self.store.get(item.id)
        self.close()
        self._away(lambda: paste.path_to_clipboard(self.store, entry) and sounds.play("copy", self.player))

    def go_to(self, target: str) -> None:
        self.close()
        try:
            child = subprocess.Popen(["xdg-open", target], env=client.clean(), start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        except OSError as exc:
            print(f"magpie: xdg-open: {exc}", file=sys.stderr, flush=True)
            return
        self._away(child.wait)

    def pop_out(self, item) -> None:
        image = QtGui.QImage(str(self.store.file_of(item))) if "svg" not in item.mime else self.ui.pictures.whole(item, self.store.file_of(item))
        if image is None or image.isNull():
            self.ui.say("This picture cannot be read")
            return
        room, dpr = self.screen.availableGeometry().size(), self.win.devicePixelRatio()
        size = QtCore.QSizeF(image.width() / dpr, image.height() / dpr)
        most = QtCore.QSizeF(room.width() * 0.7, room.height() * 0.7)
        if size.width() > most.width() or size.height() > most.height():
            size = size.scaled(most, QtCore.Qt.AspectRatioMode.KeepAspectRatio)
        self.close()
        window, key = self.pop.create(self.engine.rootContext()), f"pop-{item.id}-{time.monotonic_ns()}"
        self.ui.pictures.provider.pinned[key] = image
        window.setTitle(Path(item.path).name if item.path else "Picture")
        window.setScreen(self.screen)
        window.resize(max(80, round(size.width())), max(60, round(size.height())))
        window.setProperty("picture", f"image://magpie/made/{key}")
        self.pops.append(window)

        def gone(visible: bool):
            if not visible and window in self.pops:
                self.pops.remove(window)
                self.ui.pictures.provider.pinned.pop(key, None)
                window.deleteLater()

        window.setVisible(True)
        window.visibleChanged.connect(gone)

    # -- pulling a picture out ---------------------------------------------------------------------------------------

    def drag(self, item, key: str) -> None:
        if not self.dragging:
            QtCore.QTimer.singleShot(0, lambda: self._drag(item, key))

    def _drag(self, item, key: str) -> None:
        mime = drag.pack(self.store, item)
        if mime is None:
            return
        self.dragging, self.leaving = True, False
        pull = QtGui.QDrag(self.win)
        pull.setMimeData(mime)
        image = self.ui.pictures.provider.kept.get(key) or QtGui.QImage(str(self.store.file_of(item)))
        if not image.isNull():
            pixmap = drag.handle(image, self.win.devicePixelRatio())
            pull.setPixmap(pixmap)
            pull.setHotSpot(QtCore.QPoint(round(pixmap.deviceIndependentSize().width() / 2), round(pixmap.deviceIndependentSize().height() / 2)))
        pull.exec(QtCore.Qt.DropAction.CopyAction)
        self.dragging = False
        if self.leaving:
            self.leaving = False
            self.close()

    def drag_left(self) -> None:
        """The pointer is out: get out of the way, and stay alive for the drop."""
        if self.dragging and not self.leaving:
            self.leaving = True
            self.is_open = False
            self._clear_catchers()
            self._show(False)
            self.win.setProperty("keys", False)
            self.ui.put(shown=False, settled=False)

    def _end_drag(self) -> None:
        if self.dragging:
            QtGui.QDrag.cancel()
            self.dragging = self.leaving = False

    # -- the bus -------------------------------------------------------------------------------------------------------

    def answer_the_door(self) -> bool:
        name = client.bus_name()
        if name is None:
            return True
        self.door = self.door_kind(self)
        self.bus = QtDBus.QDBusConnection.sessionBus()
        self.bus.registerObject(client.PATH, self.door, QtDBus.QDBusConnection.RegisterOption.ExportAllSlots)
        for _ in range(40):                          # the one this process was a moment ago may not have hung up yet
            if self.bus.registerService(name):
                return True
            time.sleep(0.05)
        return False


def lean() -> None:
    try:
        # Every thread that decodes pictures would get a heap of its own and never give it back: 150 MB after a long scroll.
        ctypes.CDLL("libc.so.6").mallopt(-8, 2)      # M_ARENA_MAX
    except (OSError, AttributeError):
        pass


def main(argv: list[str]) -> int:
    if client.setting() != "qml":
        print("magpie: the config asks for the old window", file=sys.stderr)
        return DONE
    once = argv[argv.index("--once") + 1] if "--once" in argv[:-1] else ""
    lean()
    sys.setswitchinterval(0.0005)                    # a frame waits this long at most for a thread that computes
    form = QtGui.QSurfaceFormat.defaultFormat()
    form.setOption(QtGui.QSurfaceFormat.FormatOption.ResetNotification)
    QtGui.QSurfaceFormat.setDefaultFormat(form)
    window = Window(once)
    if not window.answer_the_door():
        print("magpie: another window has the name already", file=sys.stderr)
        return DONE
    resume = os.environ.pop("MAGPIE_RESUME", "")
    if resume:
        was = json.loads(resume)
        QtCore.QTimer.singleShot(0, lambda: window.open(was["mode"], was))
    elif once:
        QtCore.QTimer.singleShot(0, lambda: window.open(once))
    else:
        QtCore.QTimer.singleShot(0, window.warm)
    # Python handles signals only while it runs, and Qt's loop rarely calls it: a socket wakes it up.
    signals, wake = socket.socketpair()
    wake.setblocking(False)
    signals.setblocking(False)
    signal.set_wakeup_fd(wake.fileno())
    for number in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(number, lambda *_: window.app.exit(0))
    waker = QtCore.QSocketNotifier(signals.fileno(), QtCore.QSocketNotifier.Type.Read)
    waker.activated.connect(lambda *_: signals.recv(64))
    code = window.app.exec()
    if window.ear:
        window.ear.leave()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)                                   # threads may sit in a picture; nothing is left to save
