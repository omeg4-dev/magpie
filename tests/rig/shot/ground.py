"""Something to take pictures of: an invented desktop with fine lines, text and three windows, on every monitor of the nested session.
run.sh starts it before the script and stops it afterwards."""
import os
import sys

os.environ.update(QT_QPA_PLATFORM="wayland")
os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
from PySide6 import QtCore, QtGui, QtQml  # noqa: E402

BACK = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    id: w; visible: false; color: "#2c3a44"
    property int n: 0
    LayerShell.Window.scope: "rig-desktop"
    LayerShell.Window.layer: LayerShell.Window.LayerBottom
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    Rectangle { anchors.fill: parent; gradient: Gradient { orientation: Gradient.Horizontal
        GradientStop { position: 0; color: w.n ? "#46313f" : "#23424e" } GradientStop { position: 1; color: w.n ? "#8a5a4a" : "#6b8f71" } } }
    Text { x: 40; y: 30; color: "#e8efe9"; font.pixelSize: 20; text: "Invented desktop " + (w.n + 1) + "   Tue 14:32" }
}
"""
FRONT = b"""
import QtQuick
import QtQuick.Window
Window {
    id: w; visible: true; title: "Invented window " + n; width: 700; height: 500; color: n % 2 ? "#f4f1ea" : "#20242b"
    property int n: 0
    Column { x: 30; y: 26; spacing: 9
        Text { text: w.title; font.pixelSize: 24; color: w.n % 2 ? "#222" : "#eee" }
        Repeater { model: 14; Text { required property int index; font.pixelSize: 14; color: w.n % 2 ? "#444" : "#bbb"; text: "Line " + index + ": the quick brown fox jumps over the lazy dog 0123456789" } }
        Row { Repeater { model: 160; Rectangle { required property int index; width: 1 / Screen.devicePixelRatio; height: 40; color: index % 2 ? "white" : "black" } } }
    }
}
"""
app = QtGui.QGuiApplication(["rig-ground"])
engine = QtQml.QQmlEngine()
back, front, kept = QtQml.QQmlComponent(engine), QtQml.QQmlComponent(engine), []
back.setData(BACK, QtCore.QUrl())
front.setData(FRONT, QtCore.QUrl())
for n, screen in enumerate(app.screens()):
    win = back.create()
    win.setProperty("n", n)
    win.setScreen(screen)
    win.setPosition(screen.geometry().topLeft())
    win.resize(screen.geometry().size())
    win.show()
    kept.append(win)
for n in range(int(os.environ.get("RIG_WINDOWS", "3"))):
    win = front.createWithInitialProperties({"n": n})
    kept.append(win)
asked = QtCore.QTimer(interval=50)


def look():
    """Ready when every window is really on the screen; on a busy machine that takes longer than any fixed wait."""
    if all(win.isExposed() for win in kept):
        asked.stop()
        QtCore.QTimer.singleShot(500, lambda: print("ready", flush=True))


asked.timeout.connect(look)
asked.start()
sys.exit(app.exec())
