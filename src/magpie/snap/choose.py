"""STUB (owner: Selection)."""
from __future__ import annotations
from PySide6 import QtCore
from PySide6.QtCore import Signal, Slot
from ..shot.grab import native_rect


class Choose(QtCore.QObject):
    chosen = Signal(int, object)
    whole = Signal(int)
    cancelled = Signal()

    def __init__(self, provider, look) -> None:
        super().__init__()
        self.shots = []

    def arm(self, shots, windows, pointer) -> None:
        self.shots = shots

    def disarm(self) -> None:
        self.shots = []

    @Slot(int, float, float, float, float)
    def take(self, index, x0, y0, x1, y1) -> None:
        s = self.shots[index]
        box = native_rect((x0, y0), (x1, y1), s.pw / s.width, (s.pw, s.ph))
        if box[2] > 5 and box[3] > 5:
            self.chosen.emit(index, box)

    def key(self, index, key, text, mods, pressed, auto) -> bool:
        if not pressed and key == QtCore.Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif not pressed and key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            self.whole.emit(index)
        return True
