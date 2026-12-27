"""Things on the rig's desktop that the measurements need, besides ground.py:

    beat.py [--strip] [--ears] [--page light|dark]

--strip  a bar that sweeps along the bottom left of the first monitor, in every frame somewhere else: a screen that is
         frozen is one where it has stopped. A white patch beside it shows dimming.
--ears   a window that writes down every key and pointer event it gets, with CLOCK_MONOTONIC in ms: "<ms> <what> <code>".
         Tab turns it from dark to light (for the stopwatch's own floor).
--page   an invented page under the windows, one of its pixels on one of the monitor's, on every monitor.
Prints "ready" when it is up.
"""

import os
import sys
import time

os.environ.update(QT_QPA_PLATFORM="wayland")
os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
from PySide6 import QtCore, QtGui, QtQml  # noqa: E402

STRIP = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    width: 640; height: 32; visible: true; color: "black"; flags: Qt.WindowTransparentForInput
    LayerShell.Window.scope: "rig-strip"
    LayerShell.Window.layer: LayerShell.Window.LayerTop
    LayerShell.Window.anchors: LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    Rectangle { y: 2; width: 6; height: 14; color: "white"; NumberAnimation on x { from: 0; to: 600; duration: 833; loops: Animation.Infinite } }
    Rectangle { x: 616; y: 20; width: 20; height: 10; color: "white" }
}
"""
PAGE = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    property string file: ""
    property real dpr: 1
    visible: false; color: "black"
    LayerShell.Window.scope: "rig-page"
    LayerShell.Window.layer: LayerShell.Window.LayerBottom
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    Image { source: file; width: sourceSize.width / dpr; height: sourceSize.height / dpr; smooth: false }
}
"""


def say(*what) -> None:
    print(f"{time.monotonic() * 1000:.3f}", *what, flush=True)


class Ears(QtGui.QRasterWindow):
    light = False

    def paintEvent(self, _e) -> None:
        p = QtGui.QPainter(self)
        p.fillRect(0, 0, self.width(), self.height(), QtGui.QColor("#f0ede4" if self.light else "#1d232b"))
        p.setPen(QtGui.QColor("#222" if self.light else "#dde"))
        p.drawText(24, 40, "Invented input: notes about birds")

    def event(self, e) -> bool:
        kind = e.type()
        K = QtCore.QEvent.Type
        if kind in (K.KeyPress, K.KeyRelease) and not e.isAutoRepeat():
            say("press" if kind == K.KeyPress else "release", e.nativeScanCode() - 8)
            if kind == K.KeyPress and e.key() == QtCore.Qt.Key.Key_Tab:
                self.light = not self.light
                self.update()
        elif kind == K.MouseMove:
            say("move", 0)
        elif kind == K.MouseButtonPress:
            say("button", 1)
        return super().event(e)


def main(argv: list[str]) -> int:
    app = QtGui.QGuiApplication(["rig-beat"])
    engine = QtQml.QQmlEngine()
    kept = []

    def made(source: bytes, screen, first: dict | None = None):
        part = QtQml.QQmlComponent(engine)
        part.setData(source, QtCore.QUrl())
        win = part.createWithInitialProperties({})
        assert win is not None, part.errorString()
        win.setScreen(screen)
        for name, value in (first or {}).items():
            win.setProperty(name, value)
        kept.append((part, win))
        return win

    screens = sorted(app.screens(), key=lambda s: s.name())
    if "--page" in argv:
        from drive import page                                    # only Pillow

        kind = argv[argv.index("--page") + 1]
        for screen in screens:
            dpr = screen.devicePixelRatio()
            # Qt's idea of a fractional scale is exact here (wp-fractional-scale)
            size = screen.geometry().size()
            w, h = round(size.width() * dpr), round(size.height() * dpr)
            path = f"{os.environ['RIG_OUT']}/page-{kind}-{screen.name()}.png"
            page(w, h, kind == "dark").save(path)
            win = made(PAGE, screen, {"file": QtCore.QUrl.fromLocalFile(path).toString(), "dpr": dpr})
            win.resize(size)
            win.show()
    if "--strip" in argv:
        win = made(STRIP, screens[0])
        win.show()
    if "--ears" in argv:
        ears = Ears()
        ears.setTitle("Invented input")
        ears.resize(700, 500)
        ears.show()
        kept.append(ears)
    QtCore.QTimer.singleShot(700, lambda: print("ready", flush=True))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
