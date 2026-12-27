"""The cut-out, edited where it was cut: tools, pointer, keys, crop, edges, zoom and undo. The old editor's rules, in place.

It owns the state and says what is to be seen (`Board.qml` only shows it); the marks' pixels come from `marks.py`, where the picture
lies from `place.py`. Everything here is native pixels of the monitor or pixels of the picture; QML hands over logical ones.
Pointer moves only change state. Painting happens once per frame, in the window's `afterAnimating`.
"""

from __future__ import annotations

import copy
import gc
import math
import time
from concurrent.futures import ThreadPoolExecutor

from PySide6 import QtCore, QtGui
from PySide6.QtCore import Property, Signal, Slot

from ..shot import prefs, render, shapes
from ..shot.crop import MIN_SIZE, CropBox
from ..shot.curve import RingDraw
from ..shot.model import (PALETTE, Arrow, Badge, Blur, Doc, Ellipse, Highlighter, Item, Line, Pen, Pixelate, Rect, Redact, Sticker, Text,
                          Tool, rgba)
from ..shot.render import Renderer, measure_text
from .marks import Model, Painter, Painting
from .place import Place, between, fitted as fit_into

__all__ = ["Board", "SIZES", "MARK_SIZES"]

#: Stroke-width multipliers behind the four size buttons.
SIZES = (0.6, 1.0, 1.7, 2.7)
#: The same four for arrows and rings, which are already as fat as their length asks for.
MARK_SIZES = (0.65, 1.0, 1.4, 1.9)
#: Where each kind of mark remembers its style.
STYLED = {"arrow": "arrow_style", "ellipse": "circle_style"}
#: Colour each tool starts with, as an index into PALETTE.
DEFAULT_COLOR = {Tool.HIGHLIGHTER: 2, Tool.REDACT: 8}
LETTERS = {"v": Tool.SELECT, "a": Tool.ARROW, "l": Tool.LINE, "r": Tool.RECT, "o": Tool.ELLIPSE, "p": Tool.PEN, "h": Tool.HIGHLIGHTER,
           "t": Tool.TEXT, "n": Tool.BADGE, "b": Tool.BLUR, "x": Tool.PIXELATE, "d": Tool.REDACT, "c": Tool.CROP}

# Logical pixels: how close counts.
HANDLE_PX, PICK_PX, TINY_PX, EDGE_PX, NEAR_PX = 10.0, 6.0, 4.0, 8.0, 40.0
ZOOM_STEP = 1.15
SETTLE_MS = 120         # after the last wheel notch, before the marks are painted again
HOME_MS = 160
FOOT = 140              # free below a picture shown fitted, for the tools

K = QtCore.Qt.Key
Shape = QtCore.Qt.CursorShape
RESIZE = {"nw": Shape.SizeFDiagCursor, "se": Shape.SizeFDiagCursor, "ne": Shape.SizeBDiagCursor, "sw": Shape.SizeBDiagCursor,
          "n": Shape.SizeVerCursor, "s": Shape.SizeVerCursor, "e": Shape.SizeHorCursor, "w": Shape.SizeHorCursor,
          "p0": Shape.CrossCursor, "p1": Shape.CrossCursor, "mid": Shape.OpenHandCursor}
ENTER = (int(K.Key_Return), int(K.Key_Enter))
SHIFT = QtCore.Qt.KeyboardModifier.ShiftModifier.value
CTRL = QtCore.Qt.KeyboardModifier.ControlModifier.value
OTHER = QtCore.Qt.KeyboardModifier.AltModifier.value | QtCore.Qt.KeyboardModifier.MetaModifier.value


def _rect(x, y, w, h) -> dict:
    return {"x": x, "y": y, "w": w, "h": h}


class Board(QtCore.QObject):
    saved = Signal()
    cancelled = Signal()
    asked = Signal(str)

    toolChanged = Signal()
    historyChanged = Signal()
    viewChanged = Signal()
    stateChanged = Signal()
    overlayChanged = Signal()
    opened = Signal()                       # for Board.qml: the frame arrives
    textOpened = Signal(str)                # for TextBox.qml: take the keys, with this text
    textClosed = Signal()
    _worked = Signal(object)                # from the worker thread

    #: group of properties -> the signal that says they changed
    GROUPS = {"toolChanged": ("tool", "subject", "style", "colour", "size", "fill"),
              "historyChanged": ("canUndo", "canRedo", "canDelete"),
              "viewChanged": ("zoom", "info", "picW", "picH", "frameRect", "picRect", "scale", "atHome", "openPicture", "pictureUrl"),
              "stateChanged": ("drawing", "editingText", "cropping", "pulling"),
              "overlayChanged": ("selection", "cropBox", "cursor", "textMark", "caret", "edges")}

    def __init__(self, provider, look) -> None:
        super().__init__()
        self.provider, self.look = provider, look
        self._marks = Model()
        self.painter = Painter(provider)
        self.renderer: Renderer | None = None
        self.doc = Doc(1, 1)
        self.view = Place(1, 1, (1, 1), (0, 0))
        self.shot = None
        self.room, self.dpr = (1, 1), 1.0
        self._url = ""
        self._window = None
        self._told: dict[str, object] = {}
        self._stale = False
        self._stamps: dict[int, object] = {}
        self._rough: dict[tuple, tuple] = {}
        self._pending: set[tuple] = set()
        self._asked_rough: set[tuple] = set()
        self._generation = 0
        self._work = ThreadPoolExecutor(max_workers=1, thread_name_prefix="snap-effects")
        self._worked.connect(self._done)
        self._settle = QtCore.QTimer(self, singleShot=True, interval=SETTLE_MS)
        self._settle.timeout.connect(self._dirty)
        self._way = QtCore.QVariantAnimation(self)
        self._way.setStartValue(0.0)
        self._way.setEndValue(1.0)
        self._way.setEasingCurve(QtCore.QEasingCurve.Type.OutCubic)
        self._way.valueChanged.connect(self._on_the_way)
        self._ends = ((0.0, 0.0, 1.0), (0.0, 0.0, 1.0))

        # Drawing state that outlives a picture.
        self.tool_ = Tool.SELECT
        self.styles = {kind: prefs.get(key, shapes.STYLES, shapes.STYLES[0]) for kind, key in STYLED.items()}
        self.color_index = 0
        self.tool_color: dict[Tool, int] = dict(DEFAULT_COLOR)
        self.size_index = 1
        self.filled = False
        self._reset()

    def _reset(self) -> None:
        """Everything that belongs to one picture."""
        self.selected: Item | None = None
        self.editing: Item | None = None
        self._before: tuple | None = None          # the edited text as it was
        self._cursor_at = 0
        self.crop: CropBox | None = None
        self._drag: tuple | None = None
        self._pull: tuple | None = None            # the box being pulled, in the shot
        self._pull_hot = ""
        self._follow: tuple | None = None
        self._offset: tuple | None = None          # (uid, dx, dy): a mark moved without being painted again
        self._path: list[tuple[float, float]] = []
        self._ring: RingDraw | None = None
        self._pops: dict[int, int] = {}
        self._pointer = (-1e6, -1e6)
        self._space = False
        self._eat: set[int] = set()
        self._down: set[int] = set()
        self._held = self._wanted = False
        self._upscaled = 1
        self._pinch_from = 1.0
        self._fingers = -1.0                       # when two fingers were last seen scrolling

    # -- opening and closing ---------------------------------------------------------------------------------

    def open(self, surface, *, origin, room, dpr, shot=None, fitted=False) -> None:
        """`surface` is the cut-out, `origin` its place on the monitor and `room` the monitor's size, native pixels."""
        self._forget()
        w, h = surface.get_width(), surface.get_height()
        self.room, self.dpr, self.shot = (int(room[0]), int(room[1])), float(dpr), shot
        if fitted and (w, h) != self.room:
            x, y, scale = fit_into(w, h, self.room, FOOT * self.dpr)
        else:
            x, y, scale = (0, 0, 1.0) if fitted else (int(origin[0]), int(origin[1]), 1.0)
        self.renderer = Painting(surface)
        self.renderer.home = (x, y, scale)
        self.renderer.cut_from = (x, y, w, h) if shot is not None and not fitted else None
        self.doc = Doc(w, h)
        self.doc.base = self.renderer
        self.view = Place(w, h, self.room, (x, y), scale)
        self.tool_ = Tool.SELECT
        self.color_index = self.tool_color.get(Tool.SELECT, self.color_index)
        self._show_picture()
        self._dirty()
        self.opened.emit()

    def close(self) -> None:
        self._forget()
        self.renderer, self.shot, self._url = None, None, ""
        self.doc = Doc(1, 1)
        self.view = Place(1, 1, (1, 1), (0, 0))
        self.tool_ = Tool.SELECT
        self.painter.reset(None)
        self.provider.drop("board/")
        self._dirty()

    def _forget(self) -> None:
        if self._drag is not None:
            gc.enable()
        if self.editing is not None:
            self.editing = None
            self.textClosed.emit()
        self._way.stop()
        self._settle.stop()
        self._generation += 1
        self._stamps.clear()
        self._rough.clear()
        self._pending.clear()
        self._asked_rough.clear()
        self._reset()
        self._marks.set([])

    def _show_picture(self) -> None:
        """A picture of its own size, a copy: the scene graph may look at it a little longer than the renderer lives."""
        base = self.renderer.base
        base.flush()
        image = QtGui.QImage(base.get_data(), base.get_width(), base.get_height(), base.get_stride(), QtGui.QImage.Format.Format_RGB32)
        self._url = self.provider.put("board/picture", image.copy())
        self.painter.reset(self.renderer)
        self._stamps.clear()
        self._rough.clear()
        self._pending.clear()
        self._asked_rough.clear()
        self._generation += 1

    @Slot(QtCore.QObject)
    def attach(self, window) -> None:
        """The window the picture is in now: its frames are when marks are painted."""
        if window is self._window:
            return
        if self._window is not None:
            try:
                self._window.afterAnimating.disconnect(self._frame)
            except (RuntimeError, TypeError):
                pass
        self._window = window
        if window is not None:
            window.afterAnimating.connect(self._frame)
            window.update()

    # -- one frame ------------------------------------------------------------------------------------------

    def _dirty(self) -> None:
        self._stale = True
        if self._window is not None:
            self._window.update()
        else:
            self.flush()
        self._tell()

    @Slot()
    def _frame(self) -> None:
        if self._stale:
            self.flush()

    def flush(self) -> None:
        """Make the textures fit the state."""
        self._stale = False
        self._apply_follow()
        if self.renderer is None:
            self._marks.set([])
            return
        view, k = self.view, self.view.scale
        size = (round(self.doc.width * k), round(self.doc.height * k))
        seen = (max(0, math.floor(-view.ox)), max(0, math.floor(-view.oy)),
                min(size[0], math.ceil(self.room[0] - view.ox)), min(size[1], math.ceil(self.room[1] - view.oy)))
        drag = self._drag
        active = drag[1] if drag and drag[0] in ("draw", "handle", "move", "placed") else None
        rows = []
        for item in self.doc.items:
            stamp = self._stamps.get(item.id)
            look = item.look()
            dx = dy = 0
            if isinstance(item, (Blur, Pixelate)) and (item is active or not self.renderer.effect_ready(item)):
                stamp = self.painter.preview(item, k, size, self._rough_of(item), look)
                self._stamps[item.id] = stamp
                if item is not active:
                    self._ask_effect(item)
            elif self._offset is not None and self._offset[0] == item.id and stamp is not None:
                dx, dy = self._offset[1], self._offset[2]
            elif (stamp is None or stamp.look != look or stamp.rough or (stamp.k != k and (not self._settle.isActive() or not stamp.whole))
                  or (not stamp.whole and not _covers(stamp.box, seen))):
                stamp = self._stamps[item.id] = self.painter.paint(item, k, size, seen, stamp, look, item is active)
            x, y, w, h = item.bounds()
            rows.append({"uid": item.id, "tiles": stamp.tiles, "stretch": k / stamp.k, "dx": dx, "dy": dy,
                         "pop": self._pops.get(item.id, 0), "cx": (x + w / 2) * k, "cy": (y + h / 2) * k})
        alive = {item.id for item in self.doc.items}
        for gone in [uid for uid in self._stamps if uid not in alive]:
            del self._stamps[gone]
            self.painter.forget(gone)
        self._marks.set(rows)

    def _apply_follow(self) -> None:
        if self._follow is not None:
            item, straight = self._follow
            self._follow = None
            item.follow(self._path, straight=straight)

    # -- blur and pixelate -------------------------------------------------------------------------------------

    def _strength(self) -> float:
        return max(6.0, max(self.doc.width, self.doc.height) / 90) * SIZES[self.size_index]

    def _keep_rough(self, key: tuple, made) -> tuple:
        surface, factor = made
        surface.flush()
        image = QtGui.QImage(surface.get_data(), surface.get_width(), surface.get_height(), surface.get_stride(),
                             QtGui.QImage.Format.Format_RGB32).copy()
        url = self.provider.put(f"rough/{key[0]}-{key[1]}", image)
        self._rough[key] = (url, surface.get_width(), surface.get_height(), factor)
        return self._rough[key]

    def _rough_of(self, item) -> tuple:
        key = (item.kind, round(item.strength, 1))
        return self._rough.get(key) or self._keep_rough(key, self.renderer.rough(item.kind, item.strength))

    def _prepare(self) -> None:
        """The blur tool is in the hand: have its quick preview ready before the first drag."""
        if self.renderer is None or self.tool_ not in (Tool.BLUR, Tool.PIXELATE):
            return
        kind, strength, source, generation = self.tool_.value, self._strength(), self.renderer, self._generation
        key = (kind, round(strength, 1))
        if key not in self._rough and key not in self._asked_rough:
            self._asked_rough.add(key)
            self._work.submit(lambda: self._worked.emit((generation, "rough", key, source.rough(kind, strength))))

    def _ask_effect(self, item) -> None:
        source, key, frozen, generation = self.renderer, item.look(), item.copy(), self._generation
        if key in self._pending:
            return
        self._pending.add(key)

        def work() -> None:
            try:
                source.make_effect(frozen)
            finally:
                self._worked.emit((generation, "effect", key, None))

        self._work.submit(work)

    def _done(self, what) -> None:
        generation, kind, key, made = what
        if generation != self._generation:
            return
        if kind == "rough":
            if key not in self._rough:
                self._keep_rough(key, made)
        else:
            self._pending.discard(key)
            self._dirty()

    # -- what is told ------------------------------------------------------------------------------------------------

    def _tell(self) -> None:
        for signal, names in self.GROUPS.items():
            now = tuple(getattr(self, name) for name in names)
            if self._told.get(signal) != now:
                self._told[signal] = now
                getattr(self, signal).emit()

    def _subject(self) -> str:
        """What the options are about: the selected mark, or else the tool."""
        return self.selected.kind if self.selected is not None else self.tool_.value

    def _style(self) -> str:
        subject = self._subject()
        if subject not in STYLED:
            return ""
        return getattr(self.selected, "style", None) or self.styles[subject]

    def _size(self) -> int:
        size = getattr(self.selected, "size", None)
        return MARK_SIZES.index(size) if isinstance(self.selected, (Arrow, Ellipse)) and size in MARK_SIZES else self.size_index

    def _screen(self, x: float, y: float) -> tuple[float, float]:
        """A point of the picture on the monitor, native pixels."""
        return round(self.view.ox) + x * self.view.scale, round(self.view.oy) + y * self.view.scale

    def _frame_rect(self) -> QtCore.QRectF:
        if self.renderer is None:
            return QtCore.QRectF()
        if self._pull is not None:
            return QtCore.QRectF(*self._pull)
        return self._pic_rect()

    def _pic_rect(self) -> QtCore.QRectF:
        if self.renderer is None:
            return QtCore.QRectF()
        k = self.view.scale
        return QtCore.QRectF(round(self.view.ox), round(self.view.oy), round(self.doc.width * k), round(self.doc.height * k))

    def _selection(self) -> dict:
        item = self.selected
        if (item is None or item is self.editing or self.renderer is None or (self._drag and self._drag[0] == "draw")):
            return {}
        handles = [{"name": n, "x": self._screen(*p)[0], "y": self._screen(*p)[1]} for n, p in item.handles().items()]
        out = {"handles": handles}
        if item.framed:
            x, y, w, h = item.bounds()
            out["outline"] = _rect(*self._screen(x, y), w * self.view.scale, h * self.view.scale)
        return out

    def _crop_box(self) -> dict:
        if self.crop is None:
            return {}
        x, y, w, h = self.crop.rect
        out = _rect(*self._screen(x, y), w * self.view.scale, h * self.view.scale)
        out["handles"] = [{"x": self._screen(*p)[0], "y": self._screen(*p)[1]} for p in self.crop.handles().values()]
        return out

    def _text_mark(self) -> dict:
        item = self.editing
        if item is None:
            return {}
        x, y = self._screen(item.x, item.y)
        return {"uid": item.id, "x": x, "y": y, "w": item.w * self.view.scale, "h": item.h * self.view.scale,
                "size": item.size * self.view.scale, "colour": QtGui.QColor.fromRgbF(*item.color).name()}

    def _caret(self) -> dict:
        """Where Pango, which paints the text, would put the cursor."""
        item = self.editing
        if item is None:
            return {}
        layout = render._layout(render._scratch, item.text, item.size)
        units = item.text.encode("utf-16-le")[:2 * self._cursor_at].decode("utf-16-le", "ignore")
        at = layout.index_to_pos(len(units.encode()))
        x, y = self._screen(item.x + at.x / 1024, item.y + at.y / 1024)
        return {"x": x, "y": y, "h": at.height / 1024 * self.view.scale}

    def _pullable(self) -> bool:
        return (self.renderer is not None and self.shot is not None and self.renderer.cut_from is not None and self.crop is None
                and self.tool_ is Tool.SELECT and self.editing is None and self._upscaled == 1 and self.view.at_home and not self._space)

    def _edge_at(self, px: float, py: float, reach: float) -> str:
        r = self._frame_rect()
        left, top, right, bottom = r.x(), r.y(), r.x() + r.width(), r.y() + r.height()
        if not (left - reach <= px <= right + reach and top - reach <= py <= bottom + reach):
            return ""
        name = ""
        if min(abs(py - top), abs(py - bottom)) <= reach:
            name += "n" if abs(py - top) <= abs(py - bottom) else "s"
        if min(abs(px - left), abs(px - right)) <= reach:
            name += "w" if abs(px - left) <= abs(px - right) else "e"
        return name

    def _edge_under(self, px: float, py: float) -> str:
        """The edge a press would pull. A mark under the pointer wins inside the picture, the edge outside it."""
        if not self._pullable():
            return ""
        name = self._edge_at(px, py, EDGE_PX * self.dpr)
        if name and self._frame_rect().contains(px, py) and self.doc.pick(*self.view.to_image(px, py), self._reach(PICK_PX)):
            return ""
        return name

    def _edges(self) -> dict:
        if self._pull is not None:
            return {"near": True, "hot": self._pull_hot}
        if not self._pullable() or self._drag is not None:
            return {"near": False, "hot": ""}
        px, py = self._pointer
        return {"near": bool(self._edge_at(px, py, NEAR_PX * self.dpr)), "hot": self._edge_under(px, py)}

    def _reach(self, logical: float) -> float:
        """A distance on the screen, in pixels of the picture."""
        return logical * self.dpr / self.view.scale

    def _handle_at(self, item: Item | None, x: float, y: float) -> str | None:
        if item is None:
            return None
        near = [(math.hypot(x - hx, y - hy), name) for name, (hx, hy) in item.handles().items()]
        distance, name = min(near, default=(math.inf, None))
        return name if distance <= self._reach(HANDLE_PX) else None

    def _crop_handle_at(self, x: float, y: float) -> str | None:
        if self.crop is None:
            return None
        for name, (hx, hy) in self.crop.handles().items():
            if math.hypot(x - hx, y - hy) <= self._reach(HANDLE_PX):
                return name
        return None

    def _cursor(self) -> int:
        if self.renderer is None:
            return Shape.ArrowCursor.value
        drag = self._drag
        if drag and drag[0] == "pan":
            return Shape.ClosedHandCursor.value
        if drag and drag[0] == "pull":
            return RESIZE[self._pull_hot or drag[1]].value
        if drag and drag[0] in ("move", "handle"):
            return (RESIZE[drag[2]] if drag[0] == "handle" else Shape.SizeAllCursor).value
        if drag:
            return (Shape.ArrowCursor if self.tool_ is Tool.SELECT else Shape.CrossCursor).value
        if self._space:
            return Shape.OpenHandCursor.value
        px, py = self._pointer
        x, y = self.view.to_image(px, py)
        if self.tool_ is Tool.CROP:
            name = self._crop_handle_at(x, y)
            if name:
                return RESIZE[name].value
            return (Shape.SizeAllCursor if self.crop is not None and self.crop.contains(x, y) else Shape.CrossCursor).value
        name = self._handle_at(self.selected, x, y)
        if name:
            return RESIZE.get(name, Shape.ArrowCursor).value
        edge = self._edge_under(px, py)
        if edge:
            return RESIZE[edge].value
        if self.tool_ is Tool.SELECT:
            return (Shape.SizeAllCursor if self.doc.pick(x, y, self._reach(PICK_PX)) else Shape.ArrowCursor).value
        return Shape.CrossCursor.value

    # For the tools (CONTRACT.md).
    tool = Property(str, lambda s: s.tool_.value, notify=toolChanged)
    subject = Property(str, _subject, notify=toolChanged)
    style = Property(str, _style, notify=toolChanged)
    colour = Property(int, lambda s: s.color_index, notify=toolChanged)
    size = Property(int, _size, notify=toolChanged)
    fill = Property(bool, lambda s: bool(getattr(s.selected, "fill", s.filled)), notify=toolChanged)
    canUndo = Property(bool, lambda s: s.doc.can_undo, notify=historyChanged)
    canRedo = Property(bool, lambda s: s.doc.can_redo, notify=historyChanged)
    canDelete = Property(bool, lambda s: s.selected is not None, notify=historyChanged)
    zoom = Property(int, lambda s: s.view.percent if s.renderer is not None else 100, notify=viewChanged)
    info = Property(str, lambda s: "" if s.renderer is None else
                    f"{s.doc.width} × {s.doc.height} px" + (f", {s._upscaled}× upscaled" if s._upscaled > 1 else ""), notify=viewChanged)
    drawing = Property(bool, lambda s: s._drag is not None and s._drag[0] != "pan", notify=stateChanged)
    editingText = Property(bool, lambda s: s.editing is not None, notify=stateChanged)
    cropping = Property(bool, lambda s: s.crop is not None, notify=stateChanged)
    pulling = Property(bool, lambda s: s._pull is not None, notify=stateChanged)
    picW = Property(int, lambda s: s.doc.width if s.renderer is not None else 0, notify=viewChanged)
    picH = Property(int, lambda s: s.doc.height if s.renderer is not None else 0, notify=viewChanged)

    # For Board.qml and its parts. Rectangles and points are native pixels of the monitor.
    frameRect = Property(QtCore.QRectF, _frame_rect, notify=viewChanged)
    picRect = Property(QtCore.QRectF, _pic_rect, notify=viewChanged)
    scale = Property(float, lambda s: s.view.scale, notify=viewChanged)
    atHome = Property(bool, lambda s: s.view.at_home, notify=viewChanged)
    openPicture = Property(bool, lambda s: s.renderer is not None, notify=viewChanged)
    pictureUrl = Property(str, lambda s: s._url, notify=viewChanged)
    marks = Property(QtCore.QObject, lambda s: s._marks, constant=True)
    selection = Property("QVariantMap", _selection, notify=overlayChanged)
    cropBox = Property("QVariantMap", _crop_box, notify=overlayChanged)
    textMark = Property("QVariantMap", _text_mark, notify=overlayChanged)
    caret = Property("QVariantMap", _caret, notify=overlayChanged)
    edges = Property("QVariantMap", _edges, notify=overlayChanged)
    cursor = Property(int, _cursor, notify=overlayChanged)

    # -- the tools ----------------------------------------------------------------------------------------------------

    @Slot(str)
    def setTool(self, name: str) -> None:
        if self.renderer is None:
            return
        if name == Tool.STICKER.value:            # not a mode: the picker opens, and what is picked lands on the picture
            self.finishText()
            self.asked.emit("emoji")
            return
        tool = Tool(name)
        self._take(Tool.SELECT if tool is self.tool_ else tool)

    def _take(self, tool: Tool) -> None:
        if tool is self.tool_:
            return
        self.finishText()
        if tool is not Tool.CROP:
            self.crop = None
        self.tool_ = tool
        if tool is not Tool.SELECT:
            self.selected = None
        self.color_index = self.tool_color.get(tool, self.color_index)
        self._prepare()
        self._dirty()

    @Slot()
    def nextStyle(self) -> None:
        now = self._style()
        if now:
            self.setStyle(shapes.STYLES[(shapes.STYLES.index(now) + 1) % len(shapes.STYLES)])

    @Slot(str)
    def setStyle(self, style: str) -> None:
        """For the selected mark, for the next one, and for next time."""
        kind = self._subject()
        if kind not in STYLED or style not in shapes.STYLES:
            return
        self.styles[kind] = style
        prefs.put(**{STYLED[kind]: style})
        if self.selected is not None and self.selected.style != style:
            self._checkpoint()
            self.selected.style = style
        self._dirty()

    def _checkpoint(self) -> None:
        if self.editing is None:                 # a change while typing belongs to the typing's own step
            self.doc.checkpoint()

    @Slot(int)
    def setColour(self, index: int) -> None:
        if not 0 <= index < len(PALETTE):
            return
        self.color_index = index
        self.tool_color[self.tool_] = index
        item = self.selected
        new_color = rgba(PALETTE[index])
        if item is not None and hasattr(item, "color") and not isinstance(item, (Blur, Pixelate)) and item.color != new_color:
            self._checkpoint()
            item.color = new_color
        self._dirty()

    @Slot(int)
    def setSize(self, index: int) -> None:
        if not 0 <= index < len(SIZES):
            return
        same = index == self._size()
        self.size_index = index
        self._prepare()
        if self.selected is not None and not same:
            self._checkpoint()
            self._apply_size(self.selected)
        self._dirty()

    def _apply_size(self, item: Item) -> None:
        f, doc = SIZES[self.size_index], self.doc
        if isinstance(item, (Arrow, Ellipse)):
            item.size = MARK_SIZES[self.size_index]
        elif isinstance(item, (Line, Rect, Pen, Highlighter)):
            item.width = doc.default_width() * f
        elif isinstance(item, Text):
            item.size = doc.default_text_size() * f
            measure_text(item)
        elif isinstance(item, Badge):
            item.radius = doc.badge_radius() * f
        elif isinstance(item, (Blur, Pixelate)):
            item.strength = self._strength()
        elif isinstance(item, Sticker):
            item.size = doc.default_text_size() * 3.4 * f

    @Slot(bool)
    def setFill(self, on: bool) -> None:
        self.filled = bool(on)
        item = self.selected
        if item is not None and hasattr(item, "fill") and item.fill != self.filled:
            self._checkpoint()
            item.fill = self.filled
        self._dirty()

    def _select(self, item: Item | None) -> None:
        self.selected = item
        color = getattr(item, "color", None)
        if color is not None and not isinstance(item, (Blur, Pixelate)):
            for i, hexcolor in enumerate(PALETTE):
                if all(abs(a - b) < 0.01 for a, b in zip(rgba(hexcolor)[:3], color[:3])):
                    self.color_index = i
                    break

    @Slot()
    def undo(self) -> None:
        self.finishText()
        if self._drag is None and self.doc.undo():
            self._after_history()

    @Slot()
    def redo(self) -> None:
        self.finishText()
        if self._drag is None and self.doc.redo():
            self._after_history()

    def _after_history(self) -> None:
        # The restored objects are copies; the selection points at the old ones.
        self._select(self.doc.get(self.selected.id) if self.selected is not None else None)
        self.crop = None
        if self.doc.base is not self.renderer:      # undo or redo of a crop or a pulled edge: other pixels, other size
            self._change_base(self.doc.base)
        self._dirty()

    def _change_base(self, renderer: Renderer) -> None:
        """Another cut of the same screen: what stays in both stays where it is on the monitor."""
        (ax, ay, scale), (bx, by, bscale) = self.renderer.home, renderer.home
        zoom = self.view.scale / scale
        ox, oy = self.view.ox + (bx - ax) * zoom, self.view.oy + (by - ay) * zoom
        home, now = self.view.at_home, self.view.scale
        self.renderer = renderer
        self.view = Place(renderer.width, renderer.height, self.room, (bx, by), bscale)
        if not home:
            self.view.stand(ox, oy, now)
            self.view.clamp()
        self._show_picture()

    @Slot()
    def remove(self) -> None:
        if self.selected is None or self._drag is not None:
            return
        if self.editing is not None:
            self.finishText()
            if self.selected is None:
                return
        self.doc.checkpoint()
        self.doc.remove(self.selected.id)
        self.selected = None
        self._dirty()

    @Slot()
    def save(self) -> None:
        if self.renderer is None:
            return
        if self._held:
            self._wanted = True
            return
        self.finishText()
        self.saved.emit()

    @Slot()
    def cancel(self) -> None:
        self._drop_drag()
        self._pull = None
        self._pull_hot = ""
        self.finishText()
        self.cancelled.emit()

    @Slot(bool)
    def hold(self, on: bool) -> None:
        self._held = bool(on)
        if not on and self._wanted:
            self._wanted = False
            self.save()

    def items(self) -> list:
        self.finishText()
        self._apply_follow()
        return copy.deepcopy(self.doc.items)

    def picture(self):
        return None if self.renderer is None else self.renderer.base

    def upscaled(self, surface, factor: int) -> None:
        """A sharper, larger version of the picture: the marks grow with it, and it is shown whole."""
        if self.renderer is None:
            return
        self.finishText()
        self.crop = None
        w, h = surface.get_width(), surface.get_height()
        x, y, scale = fit_into(w, h, self.room, FOOT * self.dpr)
        self.renderer = Painting(surface)
        self.renderer.home, self.renderer.cut_from = (x, y, scale), None
        self.doc.base = self.renderer
        self.doc.scale_all(factor, w, h)
        self._upscaled *= factor
        self.shot = None
        self.view = Place(w, h, self.room, (x, y), scale)
        self._show_picture()
        self._dirty()

    def addSticker(self, surface, char: str, platform: str) -> None:
        if self.renderer is None:
            return
        self.finishText()
        self.doc.checkpoint()
        size = self.doc.default_text_size() * 3.4 * SIZES[self.size_index]
        item = Sticker(x=self.doc.width / 2, y=self.doc.height / 2, size=size, char=char, platform=platform, surface=surface)
        self.doc.add(item)
        self._take(Tool.SELECT)
        self._select(item)
        self._dirty()

    def sharpened(self, surface, char: str, platform: str) -> None:
        """The same emoji with crisper pixels: not a step of its own."""
        if surface is None:
            return
        for item in self.doc.every_item():
            if isinstance(item, Sticker) and item.char == char and item.platform == platform:
                item.surface = surface
        self._dirty()

    # -- pointer (logical pixels of the monitor) -----------------------------------------------------------------------------

    def _at(self, lx: float, ly: float) -> tuple[float, float]:
        self._pointer = (lx * self.dpr, ly * self.dpr)
        return self._pointer

    @Slot(float, float)
    def hover(self, lx: float, ly: float) -> None:
        self._at(lx, ly)
        self._tell()

    @Slot(float, float, int, int)
    def press(self, lx: float, ly: float, button: int, mods: int) -> None:
        if self.renderer is None or self._drag is not None:
            return
        px, py = self._at(lx, ly)
        self._way.stop()
        gc.disable()                        # a stroke makes thousands of short-lived points; collecting can wait
        if self._space or button == QtCore.Qt.MouseButton.MiddleButton.value:
            self.finishText()
            self._drag = ("pan", px, py)
        elif button == QtCore.Qt.MouseButton.LeftButton.value:
            self.finishText()
            self._drag = self._begin(px, py)
        if self._drag is None:
            gc.enable()
        self._dirty()

    def _begin(self, px: float, py: float) -> tuple | None:
        x, y = self.view.to_image(px, py)
        tool = self.tool_
        if tool is Tool.CROP:
            name = self._crop_handle_at(x, y)
            if name is not None:
                return ("crop-handle", name)
            if self.crop is not None and self.crop.contains(x, y):
                return ("crop-move", x, y)
            return ("crop-new", x, y)
        name = self._handle_at(self.selected, x, y)
        if name is not None:
            self.doc.checkpoint()
            return ("handle", self.selected, name)
        edge = self._edge_under(px, py)
        if edge:
            box = self.renderer.cut_from
            self.selected = None
            self._pull = box
            self._pull_hot = edge
            left, top, right, bottom = box[0], box[1], box[0] + box[2], box[1] + box[3]
            return ("pull", edge, box, (left if "w" in edge else right) - px, (top if "n" in edge else bottom) - py)
        if tool is Tool.SELECT:
            item = self.doc.pick(x, y, self._reach(PICK_PX))
            self._select(item)
            if item is None:
                return None
            self.doc.checkpoint()
            self.doc.raise_to_top(item.id)
            return ("move", item, x, y, 0, 0)
        if tool is Tool.TEXT:
            existing = self.doc.pick(x, y, self._reach(PICK_PX))
            if isinstance(existing, Text):
                self._edit_text(existing)
            else:
                self._new_text(x, y)
            return None
        self.doc.checkpoint()
        self._path, self._ring = [(x, y)], RingDraw(x, y)
        item = self._make(tool, x, y)
        self.doc.add(item)
        self._select(item)
        return ("placed", item, x, y) if tool is Tool.BADGE else ("draw", item, x, y)

    def _make(self, tool: Tool, x: float, y: float) -> Item:
        color, doc, f = rgba(PALETTE[self.color_index]), self.doc, SIZES[self.size_index]
        width = doc.default_width() * f
        if tool is Tool.ARROW:
            return Arrow(p0=(x, y), p1=(x, y), color=color, style=self.styles["arrow"], size=MARK_SIZES[self.size_index], unit=doc.unit)
        if tool is Tool.LINE:
            return Line(p0=(x, y), p1=(x, y), color=color, width=width)
        if tool is Tool.RECT:
            return Rect(p0=(x, y), p1=(x, y), color=color, width=width, fill=self.filled)
        if tool is Tool.ELLIPSE:
            return Ellipse(p0=(x, y), p1=(x, y), color=color, style=self.styles["ellipse"], size=MARK_SIZES[self.size_index], unit=doc.unit,
                           fill=self.filled)
        if tool is Tool.PEN:
            return Pen(points=[(x, y)], color=color, width=width)
        if tool is Tool.HIGHLIGHTER:
            return Highlighter(points=[(x, y)], color=color, width=width)
        if tool is Tool.BADGE:
            return Badge(x=x, y=y, n=doc.next_badge(), color=color, radius=doc.badge_radius() * f)
        if tool is Tool.BLUR:
            return Blur(p0=(x, y), p1=(x, y), strength=self._strength())
        if tool is Tool.PIXELATE:
            return Pixelate(p0=(x, y), p1=(x, y), strength=self._strength())
        return Redact(p0=(x, y), p1=(x, y), color=color)

    @Slot(float, float, int)
    def move(self, lx: float, ly: float, mods: int) -> None:
        if self._drag is None:
            self.hover(lx, ly)
            return
        px, py = self._at(lx, ly)
        x, y = self.view.to_image(px, py)
        kind, shift = self._drag[0], bool(mods & SHIFT)
        if kind == "pan":
            _, last_x, last_y = self._drag
            self._drag = ("pan", px, py)
            if self.view.pan(px - last_x, py - last_y):
                self._moved_view()
            return
        if kind == "pull":
            self._pull, self._pull_hot = self._pull_state(px, py)
        elif kind.startswith("crop"):
            self._crop_update(kind, x, y, shift)
        elif kind == "move":
            _, item, sx, sy, ax, ay = self._drag
            # Whole screen pixels from the start, so that the textures can simply be moved along.
            nx, ny = round((x - sx) * self.view.scale), round((y - sy) * self.view.scale)
            item.translate((nx - ax) / self.view.scale, (ny - ay) / self.view.scale)
            self._drag = ("move", item, sx, sy, nx, ny)
            self._offset = (item.id, nx, ny) if self._can_slide(item) else None
        elif kind == "handle":
            _, item, name = self._drag
            item.drag_handle(name, x, y, keep_ratio=shift)
            if isinstance(item, Text):
                measure_text(item)
        elif kind == "draw":
            self._draw_to(self._drag[1], x, y, shift)
        elif kind == "placed":
            _, item, last_x, last_y = self._drag
            item.translate(x - last_x, y - last_y)
            self._drag = ("placed", item, x, y)
        self._dirty()

    def _can_slide(self, item: Item) -> bool:
        """Whether a moved mark looks the same elsewhere, and was painted all of it."""
        stamp = self._stamps.get(item.id)
        if isinstance(item, (Blur, Pixelate)) or stamp is None or not stamp.whole or stamp.k != self.view.scale:
            return False
        if self._offset is not None and self._offset[0] == item.id:
            return True
        x0, y0, x1, y1 = stamp.box
        return x0 > 0 and y0 > 0 and x1 < round(self.doc.width * stamp.k) and y1 < round(self.doc.height * stamp.k)

    def _draw_to(self, item: Item, x: float, y: float, shift: bool) -> None:
        if isinstance(item, (Pen, Highlighter)):
            last = item.points[-1]
            if math.hypot(x - last[0], y - last[1]) >= self._reach(1.5):
                item.points.append((x, y))
        elif isinstance(item, Arrow):
            # The curve is the hand's: it is fitted to the whole path, once a frame.
            if math.dist(self._path[-1], (x, y)) >= self._reach(1.0) or len(self._path) < 2:
                self._path.append((x, y))
            else:
                self._path[-1] = (x, y)
            self._follow = (item, shift)
        elif isinstance(item, Ellipse):
            item.p0, item.p1 = self._ring.to(x, y, square=shift)
        elif isinstance(item, Line):
            item.drag_handle("p1", x, y, keep_ratio=shift)
        else:
            start = self._drag[2], self._drag[3]      # rectangles and regions: the corner you started at stays put
            if shift:
                side = max(abs(x - start[0]), abs(y - start[1]))
                x = start[0] + math.copysign(side, x - start[0] or 1)
                y = start[1] + math.copysign(side, y - start[1] or 1)
            item.p0, item.p1 = start, (x, y)

    @Slot(float, float, int)
    def release(self, lx: float, ly: float, mods: int) -> None:
        if self._drag is None:
            return
        px, py = self._at(lx, ly)
        drag = self._drag
        self._apply_follow()
        self._drag = None
        self._offset = None
        gc.enable()
        kind = drag[0]
        if kind == "pull":
            self._drag = drag
            box, _ = self._pull_state(px, py)
            self._drag = None
            self._pull = None
            self._pull_hot = ""
            self._cut_again(box)
        elif kind.startswith("crop"):
            if self.crop is not None and not self.crop.big_enough:
                self.crop = None                       # a click, or a sliver: nothing to crop
        elif kind == "move" and not (drag[4] or drag[5]):
            self.doc.discard_checkpoint()
        elif kind == "draw" and self._degenerate(drag[1]):
            self.doc.discard_checkpoint()
            self.doc.remove(drag[1].id)
            self.selected = None
        elif kind == "draw" and isinstance(drag[1], (Arrow, Ellipse)):
            self._pops[drag[1].id] = self._pops.get(drag[1].id, 0) + 1
        if kind in ("draw", "handle", "move"):
            self._stamps.pop(drag[1].id, None)          # painted while in the hand, piece by piece; once more in one go
        self._dirty()

    def _degenerate(self, item: Item) -> bool:
        reach = self._reach(TINY_PX)
        if isinstance(item, (Arrow, Line)):
            return item.length() < reach
        if isinstance(item, (Rect, Ellipse, Blur, Pixelate, Redact)):
            _, _, w, h = item.bounds()
            return w < reach and h < reach
        return False

    @Slot(float, float)
    def doubleClick(self, lx: float, ly: float) -> None:
        if self.renderer is None:
            return
        x, y = self.view.to_image(*self._at(lx, ly))
        if self.tool_ is Tool.CROP:
            if self.crop is not None and self.crop.contains(x, y):
                self._drop_drag()
                self._apply_crop()
            return
        item = self.doc.pick(x, y, self._reach(PICK_PX))
        if isinstance(item, Text) and item is not self.editing:
            self._drop_drag()
            self._edit_text(item)
            self._dirty()

    def _drop_drag(self) -> None:
        """The second press of a double click began something that will not happen."""
        if self._drag is None:
            return
        if self._drag[0] == "move":
            self.doc.discard_checkpoint()
        self._drag = self._offset = None
        gc.enable()

    # -- pulling the edges ---------------------------------------------------------------------------------------------------

    def _pull_state(self, px: float, py: float) -> tuple[tuple[int, int, int, int], str]:
        """Current box and active edge while pulling; dragging past the opposite edge flips onto the other side."""
        _, name, (x, y, w, h), gx, gy = self._drag
        ex, ey = round(px + gx), round(py + gy)
        if "w" in name:
            left, right, hx = _pull_axis(x + w, ex, "w", self.shot.pw, "w", "e")
        elif "e" in name:
            left, right, hx = _pull_axis(x, ex, "e", self.shot.pw, "w", "e")
        else:
            left, right, hx = x, x + w, ""
        if "n" in name:
            top, bottom, hy = _pull_axis(y + h, ey, "n", self.shot.ph, "n", "s")
        elif "s" in name:
            top, bottom, hy = _pull_axis(y, ey, "s", self.shot.ph, "n", "s")
        else:
            top, bottom, hy = y, y + h, ""
        return (left, top, right - left, bottom - top), hy + hx

    def _cut_again(self, box: tuple[int, int, int, int]) -> None:
        old = self.renderer.cut_from
        if box == old:
            return
        renderer = Painting(self.shot.cut(box))
        renderer.home, renderer.cut_from = (box[0], box[1], 1.0), box
        self.doc.crop(box[0] - old[0], box[1] - old[1], box[2], box[3], renderer)
        self._change_base(renderer)
        self.selected = None

    # -- crop ------------------------------------------------------------------------------------------------------------------

    def _crop_update(self, kind: str, x: float, y: float, shift: bool) -> None:
        if kind == "crop-new":
            if self.crop is None:
                self.crop = CropBox(self.doc.width, self.doc.height)
            self.crop.draw_to((self._drag[1], self._drag[2]), x, y, keep_ratio=shift)
        elif self.crop is None:
            return
        elif kind == "crop-move":
            _, last_x, last_y = self._drag
            self.crop.move(x - last_x, y - last_y)
            self._drag = ("crop-move", x, y)
        else:
            self.crop.drag_handle(self._drag[1], x, y, keep_ratio=shift)

    def _apply_crop(self) -> None:
        crop = self.crop
        if crop is None or not crop.big_enough or self.renderer is None or self._held:
            return
        box = crop.box()
        self.crop = None
        if box != (0, 0, self.doc.width, self.doc.height):
            old = self.renderer
            x, y, scale = old.home
            renderer = old.cropped(*box)
            renderer.home = (round(x + box[0] * scale), round(y + box[1] * scale), scale)
            cut = old.cut_from
            renderer.cut_from = (cut[0] + box[0], cut[1] + box[1], box[2], box[3]) if cut else None
            self.doc.crop(*box, renderer)
            self._change_base(renderer)
            self.selected = None
        self._dirty()

    # -- text ----------------------------------------------------------------------------------------------------------------------

    def _new_text(self, x: float, y: float) -> None:
        self.doc.checkpoint()
        item = Text(x=x, y=y, text="", color=rgba(PALETTE[self.color_index]), size=self.doc.default_text_size() * SIZES[self.size_index])
        measure_text(item)
        if self.doc.width > item.size:
            item.x = max(0.0, min(item.x, self.doc.width - item.size))
        if self.doc.height > item.h:
            item.y = max(0.0, min(item.y, self.doc.height - item.h))
        self.doc.add(item)
        self._select(item)
        self._begin_editing(item, None)

    def _edit_text(self, item: Text) -> None:
        self.doc.checkpoint()
        self._select(item)
        self._begin_editing(item, item.look())

    def _begin_editing(self, item: Text, before: tuple | None) -> None:
        self.editing, self._before = item, before
        self._cursor_at = len(item.text.encode("utf-16-le")) // 2
        self.textOpened.emit(item.text)

    @Slot(str, int)
    def typed(self, text: str, cursor: int) -> None:
        """What the TextEdit holds now, and where its cursor is."""
        item = self.editing
        if item is None:
            return
        self._cursor_at = cursor
        text = text.replace("\u2028", "\n")          # what Shift+Enter makes in a TextEdit
        if text != item.text:
            item.text = text
            measure_text(item)
        self._dirty()

    @Slot()
    def finishText(self) -> None:
        item = self.editing
        if item is None:
            return
        self.editing = None
        item.text = item.text.rstrip("\n")
        if not item.text.strip():
            if self._before is None:            # a new one left empty never happened; an emptied one can be undone
                self.doc.discard_checkpoint()
            self.doc.remove(item.id)
            if self.selected is item:
                self.selected = None
        else:
            measure_text(item)
            if item.look() == self._before:
                self.doc.discard_checkpoint()
        self.textClosed.emit()
        self._dirty()

    # -- looking around ------------------------------------------------------------------------------------------------------------

    def _moved_view(self) -> None:
        if any(stamp.k != self.view.scale for stamp in self._stamps.values()):
            self._settle.start()                   # stretched while it moves, painted again when it stops
        self._dirty()

    def _zoom_at(self, px: float, py: float, factor: float) -> None:
        if self.renderer is None or self._drag is not None:
            return
        self.finishText()
        self._way.stop()
        if self.view.zoom_at(px, py, factor):
            self._moved_view()

    def _zoom_middle(self, factor: float) -> None:
        r = self._pic_rect().intersected(QtCore.QRectF(0, 0, *self.room))
        self._zoom_at(r.center().x(), r.center().y(), factor)

    @Slot()
    def fit(self) -> None:
        """Home: where the picture was cut from, or whole for one shown small."""
        if self.renderer is None or self._drag is not None or self.view.at_home:
            return
        self.finishText()
        home = (self.view.home_x, self.view.home_y, self.view.home_scale)
        self._ends = (self.view.stands(), home)
        self._way.stop()
        if not self.look.motion:
            self.view.reset()
            self._moved_view()
            return
        self._way.setDuration(HOME_MS)
        self._way.start()

    def _on_the_way(self, t) -> None:
        if self._way.state() != QtCore.QAbstractAnimation.State.Running:
            return
        self.view.stand(*(self._ends[1] if t >= 1.0 else between(*self._ends, t)))
        self._moved_view()

    @Slot(float, float, float, float, float, float, int)
    def wheel(self, lx: float, ly: float, angle_x: float, angle_y: float, pixel_x: float, pixel_y: float, mods: int) -> None:
        """A wheel zooms around the pointer; two fingers on a touchpad slide the picture (with Ctrl they zoom)."""
        px, py = self._at(lx, ly)
        # Qt says neither which it was: a wheel turns in eighths of a notch and only up and down, fingers do not.
        now = time.monotonic()
        if angle_x or angle_y % 15:
            self._fingers = now
        if (pixel_x or pixel_y) and now - self._fingers < 0.3 and not mods & CTRL:
            self._fingers = now
            if self.renderer is not None and self._drag is None:
                self.finishText()
                self._way.stop()
                if self.view.pan(pixel_x * self.dpr, pixel_y * self.dpr):
                    self._moved_view()
            return
        notches = (angle_y or angle_x) / 120
        if notches:
            self._zoom_at(px, py, ZOOM_STEP ** notches)

    @Slot(float, float, float, bool)
    def pinch(self, factor: float, lx: float, ly: float, begin: bool) -> None:
        if begin:
            self._pinch_from = self.view.scale
            return
        px, py = lx * self.dpr, ly * self.dpr
        self._zoom_at(px, py, self._pinch_from * factor / self.view.scale)

    # -- keys ------------------------------------------------------------------------------------------------------------------------

    @Slot(int, int, str, int, bool, bool, result=bool)
    def key(self, index, key, text, mods, pressed, auto) -> bool:
        if self.renderer is None:
            return False
        key, mods = int(key), int(getattr(mods, "value", mods))
        if pressed:
            return self._press_key(key, text, mods, auto)
        return self._release_key(key, auto)

    def _press_key(self, key: int, text: str, mods: int, auto: bool) -> bool:
        ctrl, shift = bool(mods & CTRL), bool(mods & SHIFT)
        if not auto:
            self._down.add(key)
            self._eat.discard(key)             # a new press, whatever the last one was for
        if self.editing is not None:
            if key == K.Key_Escape or (key in ENTER and not shift):
                self._eat.add(key)             # finishing the text is not saving: the release is eaten too
                self.finishText()
                return True
            return False
        if key == K.Key_Escape or key in ENTER:
            return True                        # acted on at the release
        if key == K.Key_Space and not ctrl:
            if not self._space:
                self._space = True
                self._tell()
            return True
        if not ctrl and (key in (K.Key_Plus, K.Key_Equal) or text in ("+", "=")):
            self._zoom_middle(ZOOM_STEP)
        elif not ctrl and (key in (K.Key_Minus,) or text == "-"):
            self._zoom_middle(1 / ZOOM_STEP)
        elif not ctrl and (key == K.Key_BracketLeft or text == "["):
            self.setSize(max(0, self._size() - 1))
        elif not ctrl and (key == K.Key_BracketRight or text == "]"):
            self.setSize(min(3, self._size() + 1))
        elif not ctrl and key == K.Key_0:
            self.fit()
        elif not ctrl and key == K.Key_U:
            self.asked.emit("upscale4" if shift else "upscale2")
        elif ctrl and key == K.Key_Z:
            self.redo() if shift else self.undo()
        elif ctrl and key == K.Key_Y:
            self.redo()
        elif key in (K.Key_Delete, K.Key_Backspace):
            self.remove()
        elif not ctrl and K.Key_1 <= key <= K.Key_9:
            self.setColour(key - int(K.Key_1))
        elif key in (K.Key_Left, K.Key_Right, K.Key_Up, K.Key_Down) and self.selected is not None:
            step = 10 if shift else 1
            self.doc.checkpoint()
            self.selected.translate({int(K.Key_Left): -step, int(K.Key_Right): step}.get(key, 0),
                                    {int(K.Key_Up): -step, int(K.Key_Down): step}.get(key, 0))
            self._dirty()
        elif not mods & (CTRL | OTHER) and K.Key_A <= key <= K.Key_Z:
            return self._letter(chr(key).lower(), auto)
        else:
            return False
        return True

    def _letter(self, letter: str, auto: bool) -> bool:
        if letter == "e":
            if not auto:
                self.setTool(Tool.STICKER.value)
            return True
        if letter == "f" and self._subject() in ("rect", "ellipse"):
            if not auto:
                self.setFill(not self.fill)
            return True
        tool = LETTERS.get(letter)
        if tool is None:
            return False
        if not auto:
            if tool is self.tool_ and tool.value in STYLED:
                self.nextStyle()
            else:
                self._take(tool)
        return True

    def _release_key(self, key: int, auto: bool) -> bool:
        if auto:
            return True
        down = key in self._down
        self._down.discard(key)
        if key == K.Key_Space and self._space:
            self._space = False
            self._tell()
            return self.editing is None
        if key in self._eat:
            self._eat.discard(key)
            return True
        if self.editing is not None:
            return False
        if key == K.Key_Escape:
            if not down:
                return True                    # its press belonged to someone else
            if self.crop is not None:          # Esc drops the box, not the screenshot
                self._drop_drag()
                self.crop = None
                self._dirty()
            else:
                self.cancel()
            return True
        if key in ENTER:
            if not down:
                return True
            if self.crop is not None and self.crop.big_enough:
                self._apply_crop()
            else:
                self.save()
            return True
        return False


def _pull_axis(anchor: int, pos: int, side: str, limit: int, neg: str, pos_name: str) -> tuple[int, int, str]:
    if side == neg:
        if pos <= anchor or anchor + MIN_SIZE > limit:
            return max(0, min(pos, anchor - MIN_SIZE)), anchor, neg
        return anchor, min(limit, max(pos, anchor + MIN_SIZE)), pos_name
    if pos >= anchor or anchor - MIN_SIZE < 0:
        return anchor, min(limit, max(pos, anchor + MIN_SIZE)), pos_name
    return max(0, min(pos, anchor - MIN_SIZE)), anchor, neg


def _covers(box, seen) -> bool:
    return box[0] <= seen[0] and box[1] <= seen[1] and box[2] >= seen[2] and box[3] >= seen[3]
