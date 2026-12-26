"""STUB (owner: Canvas)."""
from __future__ import annotations
import copy
from PySide6 import QtCore, QtGui
from PySide6.QtCore import Property, Signal
from ..shot.model import Doc
from ..shot.render import Renderer


class Board(QtCore.QObject):
    saved = Signal()
    cancelled = Signal()
    asked = Signal(str)
    changed = Signal()

    def __init__(self, provider, look) -> None:
        super().__init__()
        self.provider, self.at, self.url = provider, (0, 0, 0, 0), ""
        self.renderer, self.doc = None, Doc(1, 1)

    x = Property(int, lambda s: s.at[0], notify=changed)
    y = Property(int, lambda s: s.at[1], notify=changed)
    w = Property(int, lambda s: s.at[2], notify=changed)
    h = Property(int, lambda s: s.at[3], notify=changed)
    picture_ = Property(str, lambda s: s.url, notify=changed)

    def open(self, surface, *, origin, room, dpr, shot=None, fitted=False) -> None:
        self.renderer, self.doc = Renderer(surface), Doc(surface.get_width(), surface.get_height())
        self.at = (*origin, surface.get_width(), surface.get_height())
        self.url = self.provider.put("board", QtGui.QImage(surface.get_data(), self.at[2], self.at[3], surface.get_stride(), QtGui.QImage.Format.Format_RGB32))
        self.changed.emit()

    def close(self) -> None:
        self.renderer, self.url = None, ""
        self.changed.emit()

    def items(self) -> list:
        return copy.deepcopy(self.doc.items)

    def key(self, index, key, text, mods, pressed, auto) -> bool:
        if not pressed and key == QtCore.Qt.Key.Key_Escape:
            self.cancelled.emit()
        elif not pressed and key in (QtCore.Qt.Key.Key_Return, QtCore.Qt.Key.Key_Enter):
            self.saved.emit()
        return True
