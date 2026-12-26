"""What `Theme.qml` of the clipboard window asks its `ui` for: colours from the wallpaper, the font, the scale, and whether things move."""

from __future__ import annotations

import os
from pathlib import Path

from PySide6 import QtCore
from PySide6.QtCore import Property, Signal

from .. import palette
from ..window.bridge import fonts
from ..window.look import roles

__all__ = ["Look"]


class Look(QtCore.QObject):
    themeChanged = Signal()
    frameChanged = Signal()
    motionChanged = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.where = Path(os.environ.get("MAGPIE_PALETTE") or palette.WHERE)
        self._sans, self._weight = fonts()
        self._dpr, self._motion = 1.0, True
        self._theme = roles(palette.read(self.where))
        self._soon = QtCore.QTimer(self, singleShot=True, interval=80)
        self._soon.timeout.connect(self._dress)
        self._eyes = QtCore.QFileSystemWatcher(self)
        self._eyes.fileChanged.connect(lambda _p: self._soon.start())
        self._eyes.directoryChanged.connect(lambda _p: self._soon.start())
        self._watch()

    theme = Property("QVariantMap", lambda self: self._theme, notify=themeChanged)
    sans = Property(str, lambda self: self._sans, notify=frameChanged)
    weight = Property(int, lambda self: self._weight, notify=frameChanged)
    dpr = Property(float, lambda self: self._dpr, notify=frameChanged)
    motion = Property(bool, lambda self: self._motion, notify=motionChanged)

    def scale(self, dpr: float) -> None:
        if dpr != self._dpr:
            self._dpr = dpr
            self.frameChanged.emit()

    def move(self, on: bool) -> None:
        if on != self._motion:
            self._motion = on
            self.motionChanged.emit()

    def _watch(self) -> None:
        known = {*self._eyes.files(), *self._eyes.directories()}
        new = [str(p) for p in (self.where, *(self.where / n for n in palette.FILES)) if p.exists() and str(p) not in known]
        if new:
            self._eyes.addPaths(new)

    def _dress(self) -> None:
        self._watch()                                # the file was replaced, not written
        found = roles(palette.read(self.where))
        if found != self._theme:
            self._theme = found
            self.themeChanged.emit()
