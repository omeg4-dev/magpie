"""What the bar next to the cut-out knows that QML cannot: which options mean something, where it may sit, upscaling, emoji, keys.

QML asks and shows (`qml/Tools.qml`); the state of tools and marks lives in `board`.
"""

from __future__ import annotations

import threading
from datetime import datetime

import cairo
from PySide6 import QtCore, QtGui
from PySide6.QtCore import Property, Signal, Slot

from ..config import load
from ..shot import output, shapes, upscale
from ..shot.model import PALETTE, Arrow, Ellipse, rgba
from ..shot.render import from_pil, paint_mark, to_pil
from .emojis import Emojis

__all__ = ["Tools", "shows", "place", "MAX_UPSCALED_PIXELS", "PREVIEW"]

MAX_UPSCALED_PIXELS = 36_000_000                 # the biggest picture a 2x/4x upscale may produce
PREVIEW = (40, 28)                               # a style preview, logical
ERROR_MS = 7000

Qt = QtCore.Qt
MODIFIERS = {Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr, Qt.Key.Key_Super_L}
ESC, ENTER = Qt.Key.Key_Escape, (Qt.Key.Key_Return, Qt.Key.Key_Enter)


def shows(subject: str) -> dict[str, bool]:
    """The options that mean something for the selected mark, or else the tool in hand."""
    found = {
        "style": subject in ("arrow", "ellipse"),
        "colour": subject not in ("blur", "pixelate", "select", "crop", "sticker", ""),
        "size": subject not in ("redact", "select", "crop", ""),
        "fill": subject in ("rect", "ellipse"),
    }
    found["any"] = any(found.values())
    return found


def place(box, screen, bar, strip: float, margin: float = 12, gap: float = 10, between: float = 6) -> dict:
    """Where the bar and its strip of options go, all in logical pixels.

    Below the cut-out, else above, with room for both; else the bar alone outside; else inside the lower edge. `side` says where
    the bar is, `over` whether the strip is above the bar.
    """
    bx, by, bw, bh = box
    width, height = screen
    w, h = bar
    need = h + between + strip
    x = min(max(bx + (bw - w) / 2, margin), max(margin, width - margin - w))
    under, over = by + bh + gap, by - gap - h
    if under >= margin and under + need <= height - margin:
        side, y, above = "below", under, False
    elif over - between - strip >= margin and over + h <= height - margin:
        side, y, above = "above", over, True
    elif under >= margin and under + h <= height - margin:
        side, y, above = "below", under, True
    elif over >= margin and over + h <= height - margin:
        side, y, above = "above", over, False
    else:
        side, above = "inside", True
        y = min(by + bh, height) - margin - h
        y = max(min(y, height - margin - h), margin + strip + between)
    return {"x": x, "y": y, "side": side, "over": above, "stripY": y - between - strip if above else y + h + between}


def preview(kind: str, style: str, colour: int, dpr: float) -> QtGui.QImage:
    """One style, drawn by the painter that will draw it, in the colour it will have."""
    w, h = PREVIEW
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, round(w * dpr), round(h * dpr))
    ctx = cairo.Context(surface)
    ctx.scale(surface.get_width() / w, surface.get_height() / h)
    color = rgba(PALETTE[colour])
    if kind == "ellipse":
        item = Ellipse(p0=(7, 5), p1=(w - 7, h - 5), color=color, style=style, size=1.25, unit=0.6)
    else:
        item = Arrow(p0=(4, h - 6), p1=(w - 5, 7), c1=(w * 0.35, h + 1), c2=(w * 0.72, h - 7), color=color, style=style, unit=0.5, size=1.1)
    paint_mark(ctx, item)
    surface.flush()
    return QtGui.QImage(surface.get_data(), surface.get_width(), surface.get_height(), surface.get_stride(),
                        QtGui.QImage.Format.Format_ARGB32_Premultiplied).copy()


class Tools(QtCore.QObject):
    appeared = Signal()                          # a new screenshot
    popupChanged = Signal()
    upChanged = Signal()
    missingChanged = Signal()
    _progress = Signal(int, float)
    _done = Signal(int, object)
    _where = Signal(int, bool, str)

    def __init__(self, board, provider, look) -> None:
        super().__init__()
        self.board, self.provider, self.look = board, provider, look
        self.emoji_ = Emojis(provider)
        self._popup = ""                         # "", "more" or "emoji"
        self._eat: set[int] = set()
        self._turn = 0
        self._job = None
        self._state, self._percent, self._error, self._factor = "idle", 0, "", 1
        self._missing, self._destination = False, ""
        self._previews: dict[tuple, list[str]] = {}
        self._available = upscale.available()
        self._forget = QtCore.QTimer(self, singleShot=True, interval=ERROR_MS)
        self._forget.timeout.connect(lambda: self._upscale_state("idle"))
        queued = Qt.ConnectionType.QueuedConnection
        self._progress.connect(self._on_progress, queued)
        self._done.connect(self._on_done, queued)
        self._where.connect(self._on_where, queued)
        self.emoji_.closed.connect(self._picker_closed)
        self.emoji_.held.connect(lambda on: self._call("hold", on))
        self.emoji_.placed.connect(lambda surface, char, platform: self._call("addSticker", surface, char, platform))
        self.emoji_.sharpened.connect(lambda surface, char, platform: self._call("sharpened", surface, char, platform))
        asked = getattr(board, "asked", None)
        if asked is not None:
            asked.connect(self.asked)
        # Thumbnails ahead of time: after the first frames, and again after every screenshot, never beside one (dragging stutters).
        self._ahead = QtCore.QTimer(self, singleShot=True, interval=1200)
        self._ahead.timeout.connect(lambda: self.emoji_.rest(True))
        self.emoji_.rest(False)
        self._ahead.start()

    # -- what QML reads ---------------------------------------------------------------------------------------------------

    emojis = Property(QtCore.QObject, lambda s: s.emoji_, constant=True)
    popup = Property(str, lambda s: s._popup, notify=popupChanged)
    upAvailable = Property(bool, lambda s: s._available, notify=upChanged)
    upState = Property(str, lambda s: s._state, notify=upChanged)         # idle, busy, error
    upProgress = Property(int, lambda s: s._percent, notify=upChanged)
    upError = Property(str, lambda s: s._error, notify=upChanged)
    upFactor = Property(int, lambda s: s._factor, notify=upChanged)
    missing = Property(bool, lambda s: s._missing, notify=missingChanged)
    destination = Property(str, lambda s: s._destination, notify=missingChanged)

    @Slot(str, result="QVariantMap")
    def shows(self, subject: str) -> dict:
        return shows(subject)

    @Slot("QRectF", float, float, float, float, float, result="QVariantMap")
    def place(self, box, width: float, height: float, bar_w: float, bar_h: float, strip: float) -> dict:
        return place((box.x(), box.y(), box.width(), box.height()), (width, height), (bar_w, bar_h), strip)

    @Slot(int, int, result="QVariantMap")
    def upInfo(self, w: int, h: int) -> dict:
        def fits(factor: int) -> bool:
            return w * h * factor * factor <= MAX_UPSCALED_PIXELS and w * h <= upscale.MAX_INPUT_PIXELS and w > 0

        return {"suggest": upscale.suggest(w, h) and self._factor == 1 and w > 0, "fits2": fits(2), "fits4": fits(4)}

    @Slot(str, int, float, result="QStringList")
    def previews(self, kind: str, colour: int, dpr: float) -> list[str]:
        if kind not in ("arrow", "ellipse") or not 0 <= colour < len(PALETTE):
            return []
        key = (kind, colour, round(dpr, 3))
        found = self._previews.get(key)
        if found is None:
            found = self._previews[key] = [self.provider.put(f"preview/{kind}/{colour}/{key[2]}/{style}", preview(kind, style, colour, dpr))
                                           for style in shapes.STYLES]
        return found

    @Slot(result="QVariantList")
    def styles(self) -> list:
        return [{"id": s, "label": shapes.LABELS[s]} for s in shapes.STYLES]

    @Slot(result="QStringList")
    def palette(self) -> list[str]:
        return list(PALETTE)

    # -- coming and going -------------------------------------------------------------------------------------------------

    def opened(self) -> None:
        self._turn += 1
        self._cancel_job()
        self._set_popup("")
        self.emoji_.forget()
        self._eat.clear()
        self._factor = 1
        self._upscale_state("idle")
        self._missing, self._destination = False, ""
        self.missingChanged.emit()
        QtCore.QTimer.singleShot(0, self._ask_where)       # a dead drive may take its time, the first frame may not
        self.appeared.emit()

    def closed(self) -> None:
        self._turn += 1
        self._cancel_job()
        self._set_popup("")
        self.emoji_.forget()
        self._eat.clear()
        self._upscale_state("idle")

    def _ask_where(self) -> None:
        turn = self._turn

        def ask() -> None:
            c = load()
            path, fell_back = output.target_path(datetime.now(), root=c.shots_root, fallback=c.shots_fallback)
            self._where.emit(turn, fell_back, str(path.parent))

        threading.Thread(target=ask, name="shot-where", daemon=True).start()

    def _on_where(self, turn: int, missing: bool, folder: str) -> None:
        if turn == self._turn:
            self._missing, self._destination = missing, folder
            self.missingChanged.emit()

    def screen(self, phase: str) -> None:
        """The conductor's phase: anything but idle means a screenshot is on the screen."""
        if phase == "idle":
            self._ahead.start()
        else:
            self._ahead.stop()
            self.emoji_.rest(False)

    # -- popups and keys --------------------------------------------------------------------------------------------------

    def _set_popup(self, name: str) -> None:
        if name != self._popup:
            was, self._popup = self._popup, name
            if was == "emoji":
                self.emoji_.close()
            self.popupChanged.emit()

    def _picker_closed(self) -> None:
        if self._popup == "emoji":
            self._popup = ""
            self.popupChanged.emit()

    @Slot()
    def closePopup(self) -> None:
        self._set_popup("")

    @Slot()
    def openEmoji(self) -> None:
        if self._popup == "emoji":
            self._set_popup("")
            return
        self._set_popup("")
        self._call("finishText")
        self.emoji_.open()
        self._popup = "emoji"
        self.popupChanged.emit()

    @Slot()
    def openMore(self) -> None:
        if self._popup == "more":
            self._set_popup("")
            return
        self._call("finishText")
        self._set_popup("more")

    @Slot(str)
    def asked(self, what: str) -> None:
        if what == "emoji":
            self.openEmoji()
        elif what == "more":
            self.openMore()
        elif what in ("upscale2", "upscale4"):
            self._set_popup("")
            self.upscale(int(what[-1]))

    def key(self, index, key, text, mods, pressed, auto) -> bool:
        if not pressed and key in self._eat:
            if not auto:
                self._eat.discard(key)
                if key == ESC or self._popup == "more":
                    self._set_popup("")
            return True
        if self._popup == "emoji":                # normally the search field has these; this is for when it has not
            if pressed and (key == ESC or key in ENTER):
                self._eat.add(key)
            return True
        if self._popup == "more" and pressed:    # Enter closes the list, not the screenshot
            if key == ESC or key in ENTER:
                self._eat.add(key)
                return True
            if key not in MODIFIERS:
                self._set_popup("")
        return False

    # -- upscaling --------------------------------------------------------------------------------------------------------

    def _upscale_state(self, state: str, percent: int = 0, error: str = "") -> None:
        self._state, self._percent, self._error = state, percent, error
        if state == "error":
            self._forget.start()
        else:
            self._forget.stop()
        self.upChanged.emit()

    @Slot(int)
    def upscale(self, factor: int) -> None:
        w, h = getattr(self.board, "picW", 0), getattr(self.board, "picH", 0)
        if not self._available or self._job is not None or not self.upInfo(w, h)[f"fits{factor}"]:
            return
        self._call("finishText")
        if getattr(self.board, "cropping", False):
            self._call("setTool", "select")
        turn = self._turn

        def done(job) -> None:                    # on the job's own thread: the big conversion does not stop the screen
            try:
                result = from_pil(job.result())
            except upscale.Cancelled:
                return
            except Exception as error:            # noqa: BLE001
                result = str(error).strip().splitlines()[-1][:60] if str(error).strip() else "unknown error"
            self._done.emit(turn, (job, result, factor))

        try:
            self._job = upscale.start(to_pil(self.board.picture()), factor, on_progress=lambda f: self._progress.emit(turn, f), on_done=done)
        except (upscale.UpscaleError, ValueError) as error:
            self._upscale_state("error", error=str(error)[:60])
            return
        self._upscale_state("busy")

    def _on_progress(self, turn: int, fraction: float) -> None:
        if turn == self._turn and self._job is not None:
            self._upscale_state("busy", round(fraction * 100))

    def _on_done(self, turn: int, outcome) -> None:
        job, result, factor = outcome
        if turn != self._turn or job is not self._job:
            return                                # cancelled, or another screenshot is open now
        self._job = None
        if isinstance(result, str):
            self._upscale_state("error", error=f"Upscale failed: {result}")
            return
        self._factor *= factor
        self._call("upscaled", result, factor)
        self._upscale_state("idle")

    def _cancel_job(self) -> None:
        job, self._job = self._job, None
        if job is not None:
            job.cancel()

    def _call(self, name: str, *args) -> None:
        method = getattr(self.board, name, None)
        if method is not None:
            method(*args)
