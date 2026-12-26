"""STUB (owner: Tools)."""
from __future__ import annotations
from PySide6 import QtCore


class Tools(QtCore.QObject):
    def __init__(self, board, provider, look) -> None:
        super().__init__()

    def opened(self) -> None: ...
    def closed(self) -> None: ...

    def key(self, index, key, text, mods, pressed, auto) -> bool:
        return False
