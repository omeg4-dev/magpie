"""`image://magpie/…`: what Python drew, for QML. Kit's own parts ask it for icons and shadows, everything else puts its pictures here."""

from __future__ import annotations

from functools import lru_cache
from itertools import count
from pathlib import Path

from PySide6 import QtCore, QtGui, QtQuick, QtSvg

from ..window.pictures import icon as kit_icon
from ..window.pictures import shadow

__all__ = ["Provider"]

ICONS = Path(__file__).with_name("qml") / "icons"


@lru_cache(maxsize=400)
def _icon(name: str, colour: str, side: str) -> QtGui.QImage:
    path = ICONS / f"{name}.svg"
    if not path.is_file():
        return kit_icon(name, colour, side)
    image = QtGui.QImage(int(side), int(side), QtGui.QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    painter = QtGui.QPainter(image)
    drawing = path.read_text().replace("currentColor", f"#{colour}")
    QtSvg.QSvgRenderer(QtCore.QByteArray(drawing.encode())).render(painter)
    painter.end()
    return image


class Provider(QtQuick.QQuickImageProvider):
    def __init__(self) -> None:
        super().__init__(QtQuick.QQuickImageProvider.ImageType.Image)
        self.kept: dict[str, QtGui.QImage] = {}
        self._turn = count(1)
        self.nothing = QtGui.QImage(1, 1, QtGui.QImage.Format.Format_ARGB32_Premultiplied)
        self.nothing.fill(0)

    def requestImage(self, name, _size, _wanted):
        what, _, rest = name.partition("/")
        if what == "icon":
            return _icon(*rest.split("/"))
        if what == "shadow":
            return shadow(*map(int, rest.split("/")))
        return self.kept.get(rest.rpartition("/")[0], self.nothing)

    def put(self, key: str, image: QtGui.QImage) -> str:
        """Keep this picture under `key`, instead of the last one there. The url is new every time, so QML loads it."""
        self.kept[key] = image
        return f"image://magpie/made/{key}/{next(self._turn)}"

    def drop(self, start: str = "") -> None:
        for key in [k for k in self.kept if k.startswith(start)]:
            del self.kept[key]
