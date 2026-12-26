"""STUB (owner: Finish)."""
from __future__ import annotations
from datetime import datetime
from PySide6 import QtCore
from PySide6.QtCore import Signal
from ..config import load
from ..shot import output


class Finish(QtCore.QObject):
    landed = Signal()

    def __init__(self, engine, provider, look) -> None:
        super().__init__()

    def go(self, renderer, items, stage, view) -> None:
        c = load()
        output.save_png(renderer.export_png(items), output.target_path(datetime.now(), root=c.shots_root, fallback=c.shots_fallback)[0])
        self.landed.emit()

    def now(self, surface) -> None: ...
    def hide_now(self) -> bool:
        return False

    def busy(self) -> bool:
        return False

    def wait(self) -> None: ...
