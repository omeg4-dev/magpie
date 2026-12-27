"""Enter: the click, the picture's way into the corner, and what happens to it while nobody waits.

The thread that draws only starts things. One thread paints the picture, encodes it and puts it into the clipboard; a
second one writes the file and the index, in the order the keys were pressed. The preview in the corner is a small surface
of its own, mapped clear at Enter and filled when the flying picture arrives on top of it, so nothing blinks.
"""

from __future__ import annotations

import math
import os
import subprocess
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from PySide6 import QtCore, QtGui, QtQml, QtQuick
from PySide6.QtCore import Signal, Slot

from .. import sounds
from ..config import load
from ..shot import output
from ..store import Store
from ..window.app import Relay, Window, hyprland
from ..window.client import clean
from ..window.drag import handle
from . import encode
from .conductor import NOWHERE, alarm

__all__ = ["Finish", "Job", "layout", "copy", "deliver", "write"]

QML = Path(__file__).with_name("qml")
ROOM = (240, 150)                                    # the picture in the corner is never larger (logical)
LEAST = (136, 76)                                    # and its card never smaller: two buttons and a word have to fit
EDGE, PAD, SPREAD, ROUND = 20, 5, 18, 8


def layout(width: int, height: int, dpr: float) -> dict:
    """Where the card and the picture lie, in logical pixels on whole native ones. A small picture is not enlarged."""
    def px(value: float) -> float:
        return round(value * dpr) / dpr

    natural = width / dpr, height / dpr
    k = min(1.0, ROOM[0] / natural[0], ROOM[1] / natural[1])
    pw, ph = (max(1, round(n * k * dpr)) / dpr for n in natural)
    cw, ch = px(max(LEAST[0], pw + 2 * PAD)), px(max(LEAST[1], ph + 2 * PAD))
    # A surface is whole logical pixels, and whole native ones too only in steps (4 at 1.25, 2 at 1.5).
    step = next((s for s in range(1, 101) if abs(s * dpr - round(s * dpr)) < 1e-6), 1)
    ww, wh = (math.ceil((c + EDGE + SPREAD) / step) * step for c in (cw, ch))
    return {"ww": ww, "wh": wh, "cx": ww - EDGE - cw, "cy": wh - EDGE - ch, "cw": cw, "ch": ch,
            "px": px((cw - pw) / 2), "py": px((ch - ph) / 2), "pw": pw, "ph": ph}


def thumbnail(surface, plan: dict, dpr: float) -> QtGui.QImage:
    """The picture at exactly the size it has in the corner, one pixel on one pixel, with soft corners."""
    surface.flush()
    whole = QtGui.QImage(surface.get_data(), surface.get_width(), surface.get_height(), surface.get_stride(), QtGui.QImage.Format.Format_RGB32)
    w, h = max(1, round(plan["pw"] * dpr)), max(1, round(plan["ph"] * dpr))
    small = whole.scaled(w, h, QtCore.Qt.AspectRatioMode.IgnoreAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation)
    made = QtGui.QImage(w, h, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    made.fill(0)
    painter = QtGui.QPainter(made)
    painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
    painter.setPen(QtCore.Qt.PenStyle.NoPen)
    painter.setBrush(QtGui.QBrush(small))
    radius = min(ROUND * dpr, min(w, h) / 3)
    painter.drawRoundedRect(QtCore.QRectF(0, 0, w, h), radius, radius)
    painter.end()
    return made


def copy(data: bytes, kind: str = "image/png", run=subprocess.run) -> None:
    """wl-copy, with the flag that tells the notifier this one needs no word."""
    flag = Path(os.environ.get("MAGPIE_QUIET") or output.IGNORE_FLAG)
    try:
        flag.touch(exist_ok=True)
    except OSError:
        pass
    run(["wl-copy", "--type", kind], input=data, check=True, timeout=10)


@dataclass(eq=False)
class Job:
    """One picture on its way out."""

    number: int = 0
    png: bytes = b""
    path: Path | None = None
    clipboard_error: Exception | None = None
    stamps: dict = field(default_factory=dict)      # name -> time.monotonic(), for the tests
    encoded: threading.Event = field(default_factory=threading.Event)
    saved: threading.Event = field(default_factory=threading.Event)


def deliver(job: Job, surface, clip=copy) -> None:
    """Encode, and into the clipboard. That comes first: it is what is pasted a second later."""
    try:
        job.png = encode.png(surface)
        job.stamps["encoded"] = time.monotonic()
    finally:
        job.encoded.set()
    try:
        clip(job.png)
        job.stamps["clipboard"] = time.monotonic()
    except Exception as error:                       # noqa: BLE001 - the file is still to be written
        job.clipboard_error = error


def write(job: Job, config, now: datetime, say=alarm, tell=output.notify, store=Store) -> None:
    """The file, then the index. Only what went wrong is said."""
    try:
        target, fell_back = output.target_path(now, root=config.shots_root, fallback=config.shots_fallback)
        output.save_png(job.png, target)
        job.path = target
        job.stamps["file"] = time.monotonic()
        try:
            index = store(config.store)
            try:
                index.add_file(target, source="screenshot", mime="image/png")
            finally:
                index.db.close()
        except Exception:                            # noqa: BLE001 - the picture is there; the next sync finds it
            traceback.print_exc()
        if job.clipboard_error is not None:
            say("Screenshot not saved cleanly", f"saved to {target}, but the clipboard failed: {job.clipboard_error}")
        elif fell_back:
            tell(output.Saved(target, True))
    except Exception as error:                       # noqa: BLE001
        traceback.print_exc()
        say("Screenshot not saved cleanly", str(error))
    finally:
        job.saved.set()


class Card:
    """The preview surface of one monitor."""

    def __init__(self, component: QtQml.QQmlComponent, engine: QtQml.QQmlEngine, screen: QtGui.QScreen) -> None:
        self.screen = screen
        self.win: QtQuick.QQuickWindow = component.create(engine.rootContext())
        if self.win is None:
            raise RuntimeError(component.errorString())
        self.win.setPersistentGraphics(True)
        self.win.setPersistentSceneGraph(True)
        Window._put_on(self.win, screen)
        self.relay = Relay()
        self.relay.show.connect(self.win.show, QtCore.Qt.ConnectionType.QueuedConnection)
        self.relay.hide.connect(self.win.hide, QtCore.Qt.ConnectionType.QueuedConnection)
        self.up = False

    def show(self, on: bool) -> None:
        if on != self.up:
            self.up = on
            (self.relay.show if on else self.relay.hide).emit()


class Finish(QtCore.QObject):
    landed = Signal()
    takeoff = Signal("QVariantMap")                  # Flight.qml: where to
    picture = Signal(str)                            # Flight.qml: the picture as it will lie there
    abort = Signal()                                 # Flight.qml: give the frame back
    _thumb = Signal(object, object)
    _uploaded = Signal(object, bool, str)

    LIFE = 6000                                      # how long the preview stays
    LEAVE = 200

    def __init__(self, engine, provider, look) -> None:
        super().__init__()
        self.engine, self.provider, self.look = engine, provider, look
        self.life = self.LIFE
        self.curl = subprocess.run                  # the tests bring their own: nothing is ever uploaded by one
        self.player = sounds.find_player()
        self.component: QtQml.QQmlComponent | None = None
        self.cards: dict[str, Card] = {}
        self.card: Card | None = None                # the one that has the latest picture
        self.job = Job()                             # the latest
        self._number = 0
        self._plan: dict = {}
        self._dpr = 1.0
        self._flew = self._pictured = self._landing = self._revealed = self._uploading = False
        self._dragging = self._left = self._hover = False
        self._pending: list[Job] = []
        self._lock = threading.Lock()
        self._encoder = ThreadPoolExecutor(1, thread_name_prefix="shot")
        self._writer = ThreadPoolExecutor(1, thread_name_prefix="shot-file")
        for pool in (self._encoder, self._writer):
            pool.submit(lambda: None)
        self._thumb.connect(self._got_thumb, QtCore.Qt.ConnectionType.QueuedConnection)
        self._uploaded.connect(self._upload_done, QtCore.Qt.ConnectionType.QueuedConnection)
        self._left_ms = self.life
        self._clock = QtCore.QTimer(self, singleShot=True, timeout=self.dismiss)
        self._bye = QtCore.QTimer(self, singleShot=True, interval=self.LEAVE, timeout=self._remove)
        self._late = QtCore.QTimer(self, singleShot=True, interval=500, timeout=self._land)
        app = QtGui.QGuiApplication.instance()
        if app is not None:
            app.screenAdded.connect(self._forget)
            app.screenRemoved.connect(self._forget)
        # Children of this object, so that they end with it: a timer that outlives it would build a surface on an engine that is gone.
        self._warming = QtCore.QTimer(self, singleShot=True, interval=200, timeout=self._warm)
        self._cooling = QtCore.QTimer(self, singleShot=True, interval=400, timeout=self._cool)
        if engine is not None and app is not None:
            engine.destroyed.connect(self._warming.stop)
            self._warming.start()

    def _warm(self) -> None:
        """Each card drawn once, clear, so that the first Enter does not pay for making them."""
        if self.card is not None or self.engine is None:
            return
        try:
            cards = [self._card(screen) for screen in QtGui.QGuiApplication.screens()]
        except Exception:                            # noqa: BLE001 - then the first save makes them, or goes without
            traceback.print_exc()
            return
        for card in cards:
            card.win.resize(*(layout(1920, 1080, 1.0)[side] for side in ("ww", "wh")))
            card.win.setMask(NOWHERE)
            card.show(True)
        self._cooling.start()

    def _cool(self) -> None:
        for card in self.cards.values():
            if card is not self.card:
                card.show(False)

    # -- the way in ------------------------------------------------------------------------------------------

    def go(self, renderer, items, stage, view) -> None:
        screen = stage.screen
        self._begin(lambda: renderer.export_surface(items), (renderer.width, renderer.height), screen, stage.dpr, flight=self.look._motion)

    def now(self, surface) -> None:
        app = QtGui.QGuiApplication.instance()
        monitors = hyprland("monitors")
        focused = next((m for m in monitors if m.get("focused")), None) if isinstance(monitors, list) else None
        screen = next((s for s in app.screens() if focused and s.name() == focused["name"]), None) or app.primaryScreen()
        dpr = float(focused.get("scale") or 1) if focused else screen.devicePixelRatio()
        self._begin(lambda: surface, (surface.get_width(), surface.get_height()), screen, dpr, flight=False, soft=True)

    def _begin(self, paint, size: tuple[int, int], screen, dpr: float, *, flight: bool, soft: bool = False) -> None:
        config, now = load(), datetime.now()
        self._number += 1
        job = Job(self._number)
        job.stamps["enter"] = time.monotonic()
        if config.shot_sound:
            threading.Thread(target=sounds.play, args=("shutter", self.player), daemon=True).start()
        self.job, self._dpr = job, dpr
        self._flew, self._pictured, self._landing, self._revealed = not flight, False, True, False
        plan = self._plan = layout(*size, dpr)
        card = None
        try:
            card = self._map(screen, plan, soft)
            if flight:
                room = screen.geometry()
                left, top = room.width() - EDGE - plan["cw"], room.height() - EDGE - plan["ch"]
                self.takeoff.emit({"x": left + plan["px"], "y": top + plan["py"], "w": plan["pw"], "h": plan["ph"],
                                   "cx": left, "cy": top, "cw": plan["cw"], "ch": plan["ch"], "spread": SPREAD})
        except Exception:                            # noqa: BLE001 - no show is no reason to lose the picture
            traceback.print_exc()
            self._flew = True
        with self._lock:
            self._pending.append(job)
        self._encoder.submit(self._work, job, paint, plan if card else None, dpr, config, now)
        self._late.start()

    def _work(self, job: Job, paint, plan, dpr: float, config, now: datetime) -> None:
        try:
            surface = paint()
            if plan is not None:
                self._thumb.emit(job, thumbnail(surface, plan, dpr))
            deliver(job, surface)
        except Exception as error:                   # noqa: BLE001
            traceback.print_exc()
            alarm("Screenshot not saved cleanly", str(error))
            job.encoded.set()
            self._done(job)
            job.saved.set()
            return
        self._writer.submit(self._file, job, config, now)

    def _file(self, job: Job, config, now: datetime) -> None:
        try:
            write(job, config, now)
        finally:
            self._done(job)

    def _done(self, job: Job) -> None:
        with self._lock:
            if job in self._pending:
                self._pending.remove(job)

    # -- the preview -----------------------------------------------------------------------------------------

    def _map(self, screen: QtGui.QScreen, plan: dict, soft: bool = False) -> Card:
        card = self._card(screen)
        if self.card is not None and self.card is not card:
            self.card.show(False)
        self.card = card
        self._clock.stop()
        self._bye.stop()
        self._uploading = self._hover = False
        win = card.win
        for name, value in (("shown", False), ("gone", False), ("status", ""), ("picture", ""), ("soft", soft and self.look._motion)):
            win.setProperty(name, value)
        win.setProperty("dpr", self._dpr)
        for name in ("cx", "cy", "cw", "ch", "px", "py", "pw", "ph"):
            win.setProperty("card_" + name, plan[name])
        win.resize(plan["ww"], plan["wh"])
        win.setMask(NOWHERE)
        card.show(True)
        return card

    def _card(self, screen: QtGui.QScreen) -> Card:
        card = self.cards.get(screen.name())
        if card is None:
            if self.component is None:
                self.component = QtQml.QQmlComponent(self.engine, QtCore.QUrl.fromLocalFile(str(QML / "Preview.qml")))
            card = self.cards[screen.name()] = Card(self.component, self.engine, screen)
        return card

    def _forget(self, _screen=None) -> None:
        old, self.cards, self.card = self.cards, {}, None
        for card in old.values():
            card.show(False)
            card.win.deleteLater()

    def _got_thumb(self, job: Job, image: QtGui.QImage) -> None:
        if job is not self.job or self.card is None or not self.card.up:
            return
        url = self.provider.put("finish", image)
        self.card.win.setProperty("picture", url)
        self._pictured = True
        self.picture.emit(url)
        if self._flew:
            self._reveal()

    @Slot()
    def flew(self) -> None:
        self._flew = True
        if self._pictured:
            self._reveal()

    def _reveal(self) -> None:
        card = self.card
        if self._revealed or card is None or not card.up:
            return
        self._revealed = True
        p = self._plan
        card.win.setMask(QtGui.QRegion(math.floor(p["cx"]), math.floor(p["cy"]), math.ceil(p["cw"]), math.ceil(p["ch"])))
        card.win.setProperty("shown", True)
        self._left_ms = self.life
        self._clock.start(self.life)
        number = self.job.number

        def swapped() -> None:
            card.win.frameSwapped.disconnect(swapped)
            if number == self.job.number:
                self._land()

        card.win.frameSwapped.connect(swapped, QtCore.Qt.ConnectionType.QueuedConnection)
        card.win.update()

    def _land(self) -> None:
        self._late.stop()
        if self._landing:
            self._landing = False
            if not self._revealed and self._pictured:
                self._flew = True
                self._reveal()
            self.job.stamps["landed"] = time.monotonic()
            self.landed.emit()

    def hide_now(self) -> bool:
        """Before a capture. The flight stops, a drag ends, the card is unmapped at once."""
        self._landing = self._pictured = False
        self._late.stop()
        self.abort.emit()
        was = self._dragging or (self.card is not None and self.card.up)
        self._end_drag()
        self._remove()
        self.job = Job(self._number)                 # whatever still arrives belongs to nothing on the screen
        return was

    @Slot(bool)
    def hover(self, on: bool) -> None:
        if on == self._hover:
            return
        self._hover = on
        if on:
            if self._clock.isActive():
                self._left_ms = self._clock.remainingTime()
                self._clock.stop()
            if self._bye.isActive():                 # the pointer came while it was leaving: it stays
                self._bye.stop()
                self._left_ms = self.LEAVE
                self.card.win.setProperty("gone", False)
        else:
            self._rest()

    def _rest(self) -> None:
        if self._revealed and not (self._hover or self._uploading or self._dragging) and not self._bye.isActive():
            self._clock.start(max(1000, self._left_ms))

    @Slot()
    def dismiss(self) -> None:
        self._clock.stop()
        if self.card is None or not self.card.up:
            return
        self.card.win.setProperty("gone", True)
        self._bye.start(self.LEAVE if self.look._motion else 0)

    def _remove(self) -> None:
        self._clock.stop()
        self._bye.stop()
        self._revealed = self._hover = False
        if self.card is not None and self.card.up:
            self.card.win.setMask(NOWHERE)
            self.card.win.setProperty("shown", False)
            self.card.show(False)

    # -- what can be done with it ----------------------------------------------------------------------------

    @Slot()
    def click(self) -> None:
        job = self.job

        def run() -> None:
            if job.saved.wait(10) and job.path is not None:
                child = subprocess.Popen(["xdg-open", str(job.path)], env=clean(), start_new_session=True, stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                child.wait()

        threading.Thread(target=run, daemon=True).start()
        self.dismiss()

    @Slot()
    def upload(self) -> None:
        if self._uploading or self.card is None:
            return
        self._uploading = True
        self._clock.stop()
        self.card.win.setProperty("status", "Uploading…")
        threading.Thread(target=self._upload, args=(self.job,), daemon=True).start()

    def _upload(self, job: Job) -> None:
        try:
            if not job.saved.wait(30) or job.path is None:
                raise output.UploadError("there is no file")
            url = output.upload_catbox(job.path, run=self.curl)
            copy(url.encode(), "text/plain;charset=utf-8")
        except Exception as error:                   # noqa: BLE001
            self._uploaded.emit(job, False, str(error))
            return
        self._uploaded.emit(job, True, url)

    def _upload_done(self, job: Job, fine: bool, what: str) -> None:
        word = "Link copied" if fine else "Upload failed"
        if job is not self.job or self.card is None or not self.card.up:      # nobody is looking at a card: say it aloud
            alarm(word, what if fine else "Still saved locally.")
            return
        self._uploading = False
        self.card.win.setProperty("status", word)
        self._left_ms = 2500
        self._rest()

    @Slot()
    def drag(self) -> None:
        if not self._dragging:
            QtCore.QTimer.singleShot(0, self._drag)

    def _drag(self) -> None:
        job, card = self.job, self.card
        if card is None or not card.up or self._dragging:
            return
        if not job.encoded.wait(3) or not job.png:
            return
        job.saved.wait(3)
        mime = QtCore.QMimeData()
        mime.setData("image/png", job.png)
        if job.path is not None:
            mime.setUrls([QtCore.QUrl.fromLocalFile(str(job.path))])
        self._dragging, self._left = True, False
        self._clock.stop()
        self._bye.stop()
        card.win.setProperty("gone", False)
        pull = QtGui.QDrag(card.win)
        pull.setMimeData(mime)
        image = QtGui.QImage.fromData(job.png, "PNG")
        if not image.isNull():
            pixmap = handle(image, self._dpr)
            pull.setPixmap(pixmap)
            pull.setHotSpot(QtCore.QPoint(round(pixmap.deviceIndependentSize().width() / 2), round(pixmap.deviceIndependentSize().height() / 2)))
        pull.exec(QtCore.Qt.DropAction.CopyAction)
        self._dragging = False
        if job is not self.job:
            return
        if self._left:
            self._left = False
            self._remove()
        else:
            self._hover = False
            self._rest()

    @Slot()
    def dragLeft(self) -> None:
        """Out of the card: get out of the way, and keep the data alive for the drop."""
        if self._dragging and not self._left:
            self._left = True
            self._remove()

    def _end_drag(self) -> None:
        if self._dragging:
            QtGui.QDrag.cancel()
            self._dragging = self._left = False

    # -- the end of the process ------------------------------------------------------------------------------

    def busy(self) -> bool:
        with self._lock:
            return bool(self._pending) or self._uploading or self._dragging

    def wait(self, seconds: float = 6) -> None:
        end = time.monotonic() + seconds
        while True:
            with self._lock:
                left = list(self._pending)
            if not left or time.monotonic() >= end:
                return
            left[-1].saved.wait(max(0.0, end - time.monotonic()))
            time.sleep(0.01)
