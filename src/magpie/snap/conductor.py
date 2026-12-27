"""One screenshot, from the key press to the picture in the corner: who is asked what, and in which order.

It draws nothing and computes nothing. The parts it conducts are in CONTRACT.md.
"""

from __future__ import annotations

import contextlib
import gc
import subprocess
import sys
import traceback
from collections import deque

from PySide6 import QtCore, QtGui, QtQml, QtQuick
from PySide6.QtCore import Property, Signal, Slot

from ..config import load
from ..window.app import Relay, Window, animations_on, hyprland
from . import capture

__all__ = ["Conductor", "Stage", "MODES"]

MODES = ("region", "monitor", "all")
NOWHERE = QtGui.QRegion(-20, -20, 4, 4)              # an empty region would mean "everywhere"


class Stage(QtCore.QObject):
    """One monitor: its surface, and what of the last grab belongs to it."""

    def __init__(self, conductor: "Conductor", screen: QtGui.QScreen, index: int) -> None:
        super().__init__(conductor)
        self.conductor, self.screen, self.index, self.name = conductor, screen, index, screen.name()
        self.dpr, self.shot, self.up, self._disposed = 1.0, None, False, False
        self.win: QtQuick.QQuickWindow = conductor.component.create(conductor.engine.rootContext())
        if self.win is None:
            raise RuntimeError(conductor.component.errorString())
        self.win.setProperty("index", index)
        self.win.setProperty("name", self.name)
        self.win.setPersistentGraphics(True)
        self.win.setPersistentSceneGraph(True)
        self.relay = Relay()
        self.relay.show.connect(self.win.show, QtCore.Qt.ConnectionType.QueuedConnection)
        self.relay.hide.connect(self.win.hide, QtCore.Qt.ConnectionType.QueuedConnection)
        self.frames, self.drawn_once = 0, False
        self.win.frameSwapped.connect(self._swapped, QtCore.Qt.ConnectionType.QueuedConnection)
        self.win.sceneGraphError.connect(self._graph_error)
        self.screen.geometryChanged.connect(self._geometry)
        self.fit()

    def fit(self) -> None:
        Window._put_on(self.win, self.screen)
        self.win.resize(self.screen.geometry().size())

    def give(self, shot, url: str) -> None:
        self.shot, self.dpr = shot, shot.pw / max(1, self.screen.geometry().width())
        self.win.setProperty("arrived", False)       # before the picture: nothing of ours may be in the first frame
        self.win.setProperty("dpr", self.dpr)
        self.win.setProperty("picture", url)

    def listen(self, on: bool) -> None:
        """Whether pointer and keys belong to this surface or to the desktop below it."""
        self.win.setProperty("keys", on)
        self.win.setMask(QtGui.QRegion(QtCore.QRect(QtCore.QPoint(0, 0), self.win.size())) if on else NOWHERE)

    def show(self, on: bool) -> None:
        if not self._disposed and on != self.up:
            self.up = on
            if on:
                self.win.setProperty("arrived", False)
                self.frames = 0
            (self.relay.show if on else self.relay.hide).emit()

    @Slot()
    def _swapped(self) -> None:
        if self._disposed:
            return
        self.frames += 1
        self.drawn_once = True
        if self.frames == 1 and self.up:
            self.win.setProperty("arrived", True)    # the untouched screen was there; now it may get dark
            self.conductor.drawn()

    @Slot(object, str)
    def _graph_error(self, _error, message: str) -> None:
        if not self._disposed:
            self.conductor.scene_error(message)

    @Slot()
    def _geometry(self, *_args) -> None:
        if not self._disposed:
            self.conductor._again.start()

    def dispose(self) -> None:
        if self._disposed:
            return
        self.show(False)
        self._disposed = True
        for sig, slot in ((self.win.frameSwapped, self._swapped),
                          (self.win.sceneGraphError, self._graph_error),
                          (self.screen.geometryChanged, self._geometry)):
            try:
                sig.disconnect(slot)
            except (RuntimeError, TypeError):
                pass
        self.win.deleteLater()
        self.deleteLater()


class Conductor(QtCore.QObject):
    phaseChanged = Signal()
    said = Signal(str)                               # for the tests: what just happened

    def __init__(self, app: QtGui.QGuiApplication, engine: QtQml.QQmlEngine, provider, look, source=None) -> None:
        super().__init__()
        self.app, self.engine, self.provider, self.look = app, engine, provider, look
        self.source = source or capture.source()
        self._phase, self.mode, self.turn = "idle", "region", 0
        self.presses: deque[str] = deque(maxlen=32)
        self.shots: list = []
        self.stages: list[Stage] = []
        self.active: Stage | None = None
        self.component = QtQml.QQmlComponent(engine)
        self.editor: QtQuick.QQuickItem | None = None
        self.view: QtQuick.QQuickItem | None = None  # Board.qml, with the picture in it
        self.nothing_drawn = lambda: None            # app.py: the graphics card did not answer
        self.scene_error = lambda _message: None
        self._dead = QtCore.QTimer(self, singleShot=True, interval=900)
        self._dead.timeout.connect(self._no_frame)
        self._hide = QtCore.QTimer(self, singleShot=True)
        self._hide.timeout.connect(self._gone)

    phase = Property(str, lambda self: self._phase, notify=phaseChanged)

    def _set(self, phase: str) -> None:
        if phase != self._phase:
            self._phase = phase
            # Collecting Python's garbage takes longer than a frame has. It can wait until the screen belongs to the desktop again.
            gc.enable() if phase == "idle" else gc.disable()
            self.phaseChanged.emit()
            self.said.emit(phase)

    # -- before the first key ---------------------------------------------------------------------------

    def build(self, folder, choose, board, tools, finish) -> None:
        self.choose, self.board, self.tools, self.finish = choose, board, tools, finish
        choose.chosen.connect(self._chosen)
        choose.whole.connect(self._whole)
        choose.cancelled.connect(self.cancel)
        board.cancelled.connect(self.cancel)
        board.saved.connect(self.save)
        finish.landed.connect(self._landed)
        self.component.loadUrl(QtCore.QUrl.fromLocalFile(str(folder / "Stage.qml")))
        if self.component.isError():
            raise RuntimeError(self.component.errorString())
        self.make_stages()
        made = QtQml.QQmlComponent(self.engine, QtCore.QUrl.fromLocalFile(str(folder / "Editor.qml")))
        self.editor = made.create(self.engine.rootContext())
        if self.editor is None:
            raise RuntimeError(made.errorString())
        self._keep = made
        # By name: PySide cannot hand over a property whose type was made in QML.
        self.view = self.editor.findChild(QtQuick.QQuickItem, "view")
        self._put_editor(self.stages[0])
        self._again = QtCore.QTimer(self, singleShot=True, interval=150)
        self._again.timeout.connect(self._screens)
        self.app.screenAdded.connect(lambda _s: self._again.start())
        self.app.screenRemoved.connect(lambda _s: self._screens())

    def make_stages(self) -> None:
        self.stages = [Stage(self, screen, n) for n, screen in enumerate(self.app.screens())]

    def _screens(self) -> None:
        """A monitor came or went. What is open belongs to a desktop that no longer exists."""
        self._again.stop()
        self._abandon()
        if self.editor is not None:
            self.editor.setParentItem(None)
        old, self.stages = self.stages, []
        for stage in old:
            stage.dispose()
        self.active = None
        if self.app.screens():
            self.make_stages()
            self._put_editor(self.stages[0])
            self.warm()
        elif self.editor is not None:
            QtCore.QMetaObject.invokeMethod(self.editor, "detach")

    def _put_editor(self, stage: Stage) -> None:
        if self.editor.property("stage") is not stage.win or self.editor.parentItem() is None:
            self.editor.setParentItem(stage.win.findChild(QtQuick.QQuickItem, "holder"))
            self.editor.setProperty("stage", stage.win)

    def warm(self) -> None:
        """Draw every surface once, clear, so that the first key press does not pay for the first frame."""
        if self._phase != "idle":
            return
        for stage in self.stages:
            if not stage.drawn_once:
                stage.listen(False)
                stage.show(True)
        if any(s.up for s in self.stages):
            self._hide.start(450)

    def warmed(self) -> bool:
        """Every surface has drawn its first frame and, when nothing is asked of it, is off the screen again."""
        return bool(self.stages) and all(s.drawn_once for s in self.stages) and not (self._phase == "idle" and self._hide.isActive())

    # -- the way in ---------------------------------------------------------------------------------------

    @Slot(str, str)
    def trigger(self, mode: str, press: str = "") -> None:
        if press:
            if press in self.presses:                # the same key press, by the slower way
                return
            self.presses.append(press)
        mode, _, flag = mode.partition(":")
        mode = mode if mode in MODES else "region"
        if self._phase == "choose":                  # the key again closes what the key opened
            self.cancel()
            return
        if self._phase in ("grab", "edit"):
            return
        if hasattr(self, "_again") and self._again.isActive():
            self._screens()
        ours = any(stage.up for stage in self.stages)
        if ours:
            self._gone()                             # the last one was still on its way out
        ours = self.finish.hide_now() or ours
        self.mode, self.turn = mode, self.turn + 1
        self._set("grab")
        if ours:                                     # hiding goes through Qt's loop, see Relay; the grab has to come after it
            QtCore.QTimer.singleShot(0, lambda turn=self.turn: turn == self.turn and self._try(mode, flag == "now", True))
        else:
            self._try(mode, flag == "now", False)

    def _try(self, mode: str, now: bool, ours: bool) -> None:
        try:
            if ours:
                self.app.sync()                      # the desktop has to have heard of it before it is asked for a picture
            self._start(mode, now)
        except Exception as error:                   # noqa: BLE001 - whatever it was, the key must work next time
            traceback.print_exc()
            self._abandon()
            alarm("Screenshot failed", str(error))

    def _start(self, mode: str, now: bool) -> None:
        self.shots = self.source.grab()
        if not self.shots:
            raise RuntimeError("no monitor gave a picture")
        self.look.move(load().shot_animation and animations_on())
        self.said.emit("grabbed")
        focused = next((s for s in self.shots if s.focused), self.shots[0])
        if now:
            whole = capture.compose(self.shots) if mode == "all" else focused.cut((0, 0, focused.pw, focused.ph))
            self._set("idle")
            self.finish.now(whole)
            return
        windows, pointer = (self.source.windows(self.shots), self.source.pointer()) if mode == "region" else ([], None)
        pairs = [(stage, shot) for stage in self.stages for shot in self.shots if shot.name == stage.name]
        if not pairs:
            raise RuntimeError("no surface on any monitor")
        for stage, shot in pairs:
            stage.give(shot, self.provider.put(f"screen/{stage.name}", shot.image()))
        if mode == "region":
            by_index = {stage.index: shot for stage, shot in pairs}
            self.choose.arm([by_index.get(n) for n in range(len(self.stages))], windows, pointer)
            self._set("choose")
            for stage, _shot in pairs:
                stage.listen(True)
                stage.show(True)
        else:
            stage = next((s for s, shot in pairs if shot is focused), pairs[0][0])
            self._edit(stage, None if mode == "monitor" else capture.compose(self.shots), (0, 0, stage.shot.pw, stage.shot.ph))
            stage.show(True)
        self._dead.start()

    # -- choosing and editing ---------------------------------------------------------------------------------

    def _chosen(self, index: int, box) -> None:
        with self._or_give_up():
            self._edit(self.stages[index], None, tuple(int(v) for v in box))

    def _whole(self, index: int) -> None:
        with self._or_give_up():
            shot = self.stages[index].shot
            self._edit(self.stages[index], None, (0, 0, shot.pw, shot.ph))

    @contextlib.contextmanager
    def _or_give_up(self):
        """A part that fails must not leave a surface on the screen that holds the keyboard."""
        try:
            yield
        except Exception as error:                   # noqa: BLE001
            traceback.print_exc()
            self._abandon()
            alarm("Screenshot failed", str(error))

    def _edit(self, stage: Stage, picture, box) -> None:
        self.active = stage
        self.look.scale(stage.dpr)
        self._put_editor(stage)
        shot = stage.shot
        self.board.open(picture if picture is not None else shot.cut(box), origin=box[:2], room=(shot.pw, shot.ph), dpr=stage.dpr,
                        shot=shot if picture is None else None, fitted=picture is not None)
        self.tools.opened()
        for each in self.stages:
            each.win.setProperty("active", each is stage)
        stage.listen(True)
        self._set("edit")
        self.choose.disarm()
        others = [other for other in self.stages if other is not stage and other.up]
        for other in others:
            self._let_go(other)
        if others and not stage.win.isActive():
            self._take_keyboard(stage, self.turn)

    def _take_keyboard(self, stage: Stage, turn: int) -> None:
        """The keyboard was on another monitor's surface. Hyprland does not hand it over when that one lets go (Esc would reach
        nobody); it gives it to a surface that asks anew, so this one stops asking for one commit and asks again."""
        def still() -> bool:
            return self._phase == "edit" and self.turn == turn and self.active is stage

        def ask(on: bool) -> None:
            if still():
                stage.win.setProperty("keys", on)
                stage.win.update()

        ask(False)
        QtCore.QTimer.singleShot(30, lambda: ask(True))

    # -- the way out --------------------------------------------------------------------------------------------

    def _let_go(self, stage: Stage) -> None:
        """The desktop has its pointer and keys back now; what is still to be seen is on its way out."""
        stage.listen(False)
        stage.win.setProperty("leaving", True)

    @Slot()
    def cancel(self) -> None:
        if self._phase not in ("choose", "edit"):
            return
        for stage in self.stages:
            self._let_go(stage)
            stage.win.setProperty("dropped", True)
        self._set("leave")
        self._hide.start(100 if self.look._motion else 0)

    @Slot()
    def save(self) -> None:
        if self._phase != "edit":
            return
        stage = self.active
        for each in self.stages:
            self._let_go(each)
        self._set("leave")
        self._hide.start(1500)                       # `landed` comes much earlier; this is for the day it does not
        with self._or_give_up():
            renderer, items = self.board.renderer, self.board.items()
            self.finish.go(renderer, items, stage, self.view)

    def _landed(self) -> None:
        if self._phase == "leave":
            self._gone()

    def _gone(self) -> None:
        self._hide.stop()
        self._dead.stop()
        self.turn += 1
        for stage in self.stages:
            stage.show(False)
            stage.listen(False)
            for name, value in (("picture", ""), ("leaving", False), ("dropped", False), ("active", False)):
                stage.win.setProperty(name, value)
            stage.shot = None
        self.choose.disarm()
        self.tools.closed()
        self.board.close()
        self.provider.drop("screen/")
        self.shots, self.active = [], None
        self._set("idle")
        if self.stages and not all(s.drawn_once for s in self.stages):
            QtCore.QTimer.singleShot(0, lambda: self._phase == "idle" and not self._hide.isActive() and self.warm())

    def _abandon(self) -> None:
        if hasattr(self, "finish"):
            self.finish.hide_now()
        self._gone()

    # -- keys, and a card that does not draw ------------------------------------------------------------------------

    @Slot(int, int, str, int, bool, bool, result=bool)
    def key(self, index: int, key: int, text: str, mods: int, pressed: bool, auto: bool) -> bool:
        if self._phase == "choose":
            return bool(self.choose.key(index, key, text, mods, pressed, auto))
        if self._phase == "edit":
            return bool(self.tools.key(index, key, text, mods, pressed, auto) or self.board.key(index, key, text, mods, pressed, auto))
        return False

    def drawn(self) -> None:
        self._dead.stop()

    def _no_frame(self) -> None:
        if self._phase in ("choose", "edit") and not any(s.frames for s in self.stages if s.up):
            self.nothing_drawn()


def alarm(title: str, body: str) -> None:
    try:
        subprocess.Popen(["notify-send", "-a", "Screenshot", "-u", "critical", "-i", "dialog-error", title, body], stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        print(f"{title}: {body}", file=sys.stderr)


_ = hyprland                                         # re-exported for the parts that ask the desktop
