"""Choosing a part of the frozen screen: which window is under the pointer, what is being dragged, what the loupe reads.

All of it is here, in whole native pixels; QML only draws. Each monitor has one `Side` with the few numbers its surface shows, set
once per pointer event, so a drag costs one signal and a handful of bindings.
"""

from __future__ import annotations

import math
import subprocess
from dataclasses import replace

from PySide6 import QtCore
from PySide6.QtCore import Property, Qt, Signal, Slot

from ..shot.grab import native_rect, nudge_step, window_at

__all__ = ["Choose", "Side", "MIN_SIDE"]

MIN_SIDE = 4            # logical pixels; smaller than this is a click, not a region
HINT_AFTER = 1500       # ms of doing nothing before the keys are named
FLASH_MS = 1400
STILL = 8               # logical pixels of pointer jitter that still count as doing nothing

NONE, WINDOW, EXACT = 0, 1, 2                     # what the bright box is: a window may be sprung to, a selection is simply there

_ARROWS = {Qt.Key.Key_Left: "Left", Qt.Key.Key_Right: "Right", Qt.Key.Key_Up: "Up", Qt.Key.Key_Down: "Down"}
_ENTER = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
_SHIFT = int(Qt.KeyboardModifier.ShiftModifier.value)


def _copy(text: str) -> bool:
    try:
        subprocess.Popen(["wl-copy", "--", text], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    return True


class Side(QtCore.QObject):
    """What one monitor shows. The box keeps its last place when there is none any more, so it can fade out where it was."""

    boxChanged = Signal()
    atChanged = Signal()
    textChanged = Signal()

    def __init__(self, parent: QtCore.QObject | None = None) -> None:
        super().__init__(parent)
        self.shot, self.windows, self.k = None, [], 1.0
        self.clear()

    def clear(self) -> None:
        self._kind, self._box = NONE, (0, 0, 0, 0)
        self._here, self._px, self._py, self._ix, self._iy = False, 0.0, 0.0, 0, 0
        self._colour, self._flash = "", ""

    kind = Property(int, lambda s: s._kind, notify=boxChanged)
    bx = Property(int, lambda s: s._box[0], notify=boxChanged)
    by = Property(int, lambda s: s._box[1], notify=boxChanged)
    bw = Property(int, lambda s: s._box[2], notify=boxChanged)
    bh = Property(int, lambda s: s._box[3], notify=boxChanged)
    here = Property(bool, lambda s: s._here, notify=atChanged)
    px = Property(float, lambda s: s._px, notify=atChanged)          # the pointer, logical, kept on the monitor
    py = Property(float, lambda s: s._py, notify=atChanged)
    ix = Property(int, lambda s: s._ix, notify=atChanged)            # the native pixel under it
    iy = Property(int, lambda s: s._iy, notify=atChanged)
    colour = Property(str, lambda s: s._colour, notify=atChanged)
    flash = Property(str, lambda s: s._flash, notify=textChanged)

    def box(self, kind: int, box=None) -> None:
        box = self._box if box is None else box
        if kind != self._kind or box != self._box:
            self._kind, self._box = kind, box
            self.boxChanged.emit()

    def at(self, x: float, y: float) -> None:
        shot, k = self.shot, self.k
        x, y = max(0.0, min(shot.width, x)), max(0.0, min(shot.height, y))
        ix, iy = min(shot.pw - 1, math.floor(x * k)), min(shot.ph - 1, math.floor(y * k))
        if (x, y) != (self._px, self._py) or not self._here:
            if (ix, iy) != (self._ix, self._iy) or not self._colour:
                self._ix, self._iy, self._colour = ix, iy, shot.hex(ix, iy)
            self._here, self._px, self._py = True, x, y
            self.atChanged.emit()

    def away(self) -> None:
        if self._here:
            self._here = False
            self.atChanged.emit()

    def say(self, text: str) -> None:
        if text != self._flash:
            self._flash = text
            self.textChanged.emit()

    def window_box(self, win) -> tuple[int, int, int, int] | None:
        """This window in native pixels, cut to the monitor; None if next to nothing of it is here."""
        x0, y0 = max(0, win.x), max(0, win.y)
        x1, y1 = min(self.shot.width, win.x + win.width), min(self.shot.height, win.y + win.height)
        if x1 - x0 < MIN_SIDE or y1 - y0 < MIN_SIDE:
            return None
        k, pw, ph = self.k, self.shot.pw, self.shot.ph
        left, top = min(pw, round(x0 * k)), min(ph, round(y0 * k))
        return left, top, min(pw, round(x1 * k)) - left, min(ph, round(y1 * k)) - top


class Choose(QtCore.QObject):
    chosen = Signal(int, object)        # stage index, (x, y, w, h) in native pixels of that monitor
    whole = Signal(int)
    cancelled = Signal()
    draggingChanged = Signal()
    hintChanged = Signal()

    def __init__(self, provider=None, look=None) -> None:
        super().__init__()
        self.copy = _copy                              # the tests put their own here
        self.sides: list[Side] = []
        self._dragging, self._hint = False, False
        self._idle = QtCore.QTimer(self, singleShot=True, interval=HINT_AFTER)
        self._idle.timeout.connect(lambda: self._show_hint(True))
        self._unflash = QtCore.QTimer(self, singleShot=True, interval=FLASH_MS)
        self._unflash.timeout.connect(lambda: [side.say("") for side in self.sides])
        self._reset()

    def _reset(self) -> None:
        self.armed = False
        self.on: int | None = None                     # the monitor the drag is on
        self.press_at = self.anchor = self.last = None  # logical, of that monitor; `anchor` wanders with Space
        self.nudge = (0, 0)
        self.space = self.shift = self.moved = False
        self.down: set[int] = set()                    # Esc and Enter that were pressed here: only those count at release
        self.first = None

    dragging = Property(bool, lambda s: s._dragging, notify=draggingChanged)
    hint = Property(bool, lambda s: s._hint, notify=hintChanged)

    @Slot(int, result=QtCore.QObject)
    def side(self, index: int) -> Side:
        while len(self.sides) <= index:
            self.sides.append(Side(self))
        return self.sides[index]

    def _set_dragging(self, on: bool) -> None:
        if on != self._dragging:
            self._dragging = on
            self.draggingChanged.emit()

    def _show_hint(self, on: bool) -> None:
        if on and (not self.armed or self._dragging):
            return
        if on != self._hint:
            self._hint = on
            self.hintChanged.emit()

    def _acted(self) -> None:
        """A press or a key: whoever does that does not need to be told."""
        self._idle.stop()
        self._show_hint(False)

    # -- in and out -------------------------------------------------------------------------------------------

    def arm(self, shots, windows, pointer) -> None:
        self.disarm()
        self.armed = True
        for index, shot in enumerate(shots):
            side = self.side(index)
            if shot is None:
                continue
            side.shot, side.k = shot, shot.pw / (shot.width or 1)
            side.windows = [w for w in (replace(w, x=w.x - shot.x, y=w.y - shot.y) for w in windows)
                            if w.x < shot.width and w.y < shot.height and w.x + w.width > 0 and w.y + w.height > 0]
        if pointer is not None:
            for side in self.sides:
                shot = side.shot
                if shot is not None and shot.x <= pointer[0] < shot.x + shot.width and shot.y <= pointer[1] < shot.y + shot.height:
                    side.at(pointer[0] - shot.x, pointer[1] - shot.y)
                    self._hover(side, pointer[0] - shot.x, pointer[1] - shot.y)
                    break
        self._idle.start()

    def disarm(self) -> None:
        self._idle.stop()
        self._unflash.stop()
        self._reset()
        self._set_dragging(False)
        self._show_hint(False)
        for side in self.sides:
            side.shot, side.windows = None, []
            side.clear()
            side.boxChanged.emit()
            side.atChanged.emit()
            side.textChanged.emit()

    def _armed_side(self, index: int) -> Side | None:
        if not self.armed or not 0 <= index < len(self.sides) or self.sides[index].shot is None:
            return None
        return self.sides[index]

    # -- pointer ------------------------------------------------------------------------------------------------

    def _hover(self, side: Side, x: float, y: float) -> None:
        win = window_at(side.windows, x, y)
        box = None if win is None else side.window_box(win)
        side.box(NONE if box is None else WINDOW, box)

    def _select(self, side: Side) -> None:
        shot = side.shot
        side.box(EXACT, native_rect(self.anchor, self.last, side.k, (shot.pw, shot.ph), self.nudge, self.shift))

    @Slot(int, float, float, int)
    def motion(self, index: int, x: float, y: float, mods: int = 0) -> None:
        side = self._armed_side(index)
        if side is None:
            return
        if self.first is None:
            self.first = (index, x, y)
        elif self._idle.isActive() and (index != self.first[0] or abs(x - self.first[1]) + abs(y - self.first[2]) > STILL):
            self._idle.stop()
        if self.on == index:
            self.shift = bool(mods & _SHIFT)
            if self.space:
                self.anchor = (self.anchor[0] + x - self.last[0], self.anchor[1] + y - self.last[1])
            moved = self.moved or (x, y) != self.press_at
            self.last = (x, y)
            side.at(x, y)
            if moved:
                self.moved = True
                self._select(side)
        elif self.on is None:
            side.at(x, y)
            self._hover(side, x, y)

    @Slot(int)
    def leave(self, index: int) -> None:
        side = self._armed_side(index)
        if side is not None and self.on != index:
            side.away()
            side.box(NONE)

    @Slot(int, float, float, int)
    def press(self, index: int, x: float, y: float, mods: int = 0) -> None:
        side = self._armed_side(index)
        if side is None:
            return
        self._acted()
        for other in self.sides:
            if other is not side and other.shot is not None:
                other.away()
                other.box(NONE)
        if not self._dragging:
            side.at(x, y)
            self._hover(side, x, y)                    # what a click would take stays bright until the pointer moves
        self.on, self.moved, self.nudge = index, False, (0, 0)
        self.shift = bool(mods & _SHIFT)
        self.press_at = self.anchor = self.last = (x, y)
        self._set_dragging(True)

    @Slot(int, float, float, int)
    def release(self, index: int, x: float, y: float, mods: int = 0) -> None:
        side = self._armed_side(index)
        if side is None or self.on != index:
            return
        if (x, y) != self.last:
            self.motion(index, x, y, mods)
        need = max(1, round(MIN_SIDE * side.k))
        box = side._box if self.moved and side._box[2] >= need and side._box[3] >= need else None
        if box is None:
            win = window_at(side.windows, *self.press_at)
            box = None if win is None else side.window_box(win)
        self.on, self.anchor, self.moved = None, None, False
        if box is None:
            self._set_dragging(False)
            self._hover(side, x, y)
            return
        side.box(EXACT, box)                           # `dragging` stays: nothing may spring between here and the editor
        self.chosen.emit(index, box)

    @Slot(int)
    def abort(self, index: int) -> None:
        """The compositor took the button away."""
        side = self._armed_side(index)
        if side is not None and self.on == index:
            self.on, self.anchor, self.moved = None, None, False
            self._set_dragging(False)
            self._hover(side, *self.last)

    # -- keys -------------------------------------------------------------------------------------------------------

    def key(self, index: int, key: int, text: str, mods: int, pressed: bool, auto: bool) -> bool:
        if not self.armed:
            return False
        if pressed:
            self._acted()
        dragged = self._armed_side(self.on) if self.on is not None else None
        if key == Qt.Key.Key_Space:
            if pressed or not auto:
                self.space = pressed
            return True
        if key == Qt.Key.Key_Shift:
            if pressed or not auto:
                self.shift = pressed
                if dragged is not None and self.moved:
                    self._select(dragged)
            return False
        if key == Qt.Key.Key_C:
            here = next((s for s in self.sides if s._here), None)
            if pressed and not auto and not self._dragging and here is not None and self.copy(here._colour):
                here.say(f"copied {here._colour}")
                self._unflash.start()
            return True
        if key in _ARROWS and dragged is not None:
            if pressed:
                step = nudge_step(_ARROWS[key], bool(mods & _SHIFT))
                self.nudge = (self.nudge[0] + step[0], self.nudge[1] + step[1])
                self.moved = True
                self._select(dragged)
            return True
        if key == Qt.Key.Key_Escape or key in _ENTER:
            # Acted on at the release: closing at the press would hand the release to the window below.
            if pressed:
                self.down.add(key)
            elif not auto and key in self.down:
                self.down.discard(key)
                if key == Qt.Key.Key_Escape:
                    self.cancelled.emit()
                else:
                    at = next((n for n, s in enumerate(self.sides) if s._here), index)
                    if self._armed_side(at) is not None:
                        self.whole.emit(at)
            return True
        return False
