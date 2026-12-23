"""The window as pictures, without a screen: for the mock-ups, the README and the tests of its states."""

from __future__ import annotations

import os
from pathlib import Path

QML = Path(__file__).with_name("qml")


def environment(scale: float = 1.25) -> None:
    """Must run before the first import of PySide6."""
    os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_SCALE_FACTOR=str(scale), QT_SCALE_FACTOR_ROUNDING_POLICY="PassThrough")
    for name in ("QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE"):
        os.environ.pop(name, None)


class Studio:
    def __init__(self, store, scale: float = 1.25, behind: str = "#5d6b70") -> None:
        from PySide6 import QtCore, QtGui, QtQuick

        from . import frame
        from .bridge import Bridge

        self.app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])
        self.ui = Bridge(store)
        self.ui.put(motion=False)
        self.ui.fit_to((2048, 1152), scale)
        self.view = QtQuick.QQuickView()
        self.warnings: list[str] = []
        engine = self.view.engine()
        engine.warnings.connect(lambda found: self.warnings.extend(w.toString() for w in found))
        engine.addImageProvider("magpie", self.ui.pictures.provider)
        engine.rootContext().setContextProperty("ui", self.ui)
        self.view.setColor(QtGui.QColor(behind))
        self.view.setResizeMode(QtQuick.QQuickView.ResizeMode.SizeRootObjectToView)
        self.view.resize(frame.LARGE[0] + 2 * frame.SHADOW, frame.LARGE[1] + 2 * frame.SHADOW)
        self.view.setSource(QtCore.QUrl.fromLocalFile(str(QML / "Panel.qml")))
        self.view.show()
        self.panel, self.scale = self.view.rootObject(), scale
        if self.panel is None:
            raise RuntimeError("\n".join(e.toString() for e in self.view.errors()))
        self.settle(400)

    def settle(self, ms: int = 60) -> None:
        from PySide6 import QtCore

        loop = QtCore.QEventLoop()
        QtCore.QTimer.singleShot(ms, loop.quit)
        loop.exec()

    def shoot(self, path: Path, wait: int = 500, crop: bool = True) -> Path:
        self.settle(wait)
        image = self.view.grabWindow()
        card, d = self.panel.findChild(type(self.panel), "card"), self.scale
        if crop and card is not None:
            m = 24
            image = image.copy(round((card.x() - m) * d), round((card.y() - m) * d), round((card.width() + 2 * m) * d), round((card.height() + 2 * m) * d))
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(str(path))
        return path
