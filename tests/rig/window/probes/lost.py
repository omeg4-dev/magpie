"""Probe 5: the graphics card goes away. Does the window notice, and is it back in software by itself?

    tests/rig/window/run.sh probes/lost.py              the GL context is destroyed while the window is open
    PROBE_NOEGL=1 tests/rig/window/run.sh probes/lost.py   there is no working driver at the start
"""

import ctypes
import os
import sys
import time

SOFT = os.environ.get("PROBE_SOFT") == "1"
BEGAN = float(os.environ.get("PROBE_BEGAN", time.monotonic()))
os.environ.update(QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1")
if SOFT:
    os.environ["QT_QUICK_BACKEND"] = "software"
else:
    os.environ["QSG_RHI_BACKEND"] = "opengl"
    if os.environ.get("PROBE_NOEGL") == "1":
        os.environ["__EGL_VENDOR_LIBRARY_FILENAMES"] = "/nonexistent.json"
from PySide6 import QtCore, QtGui, QtQml, QtQuick  # noqa: E402, F401

QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    width: 800; height: 500; color: "transparent"
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    Rectangle { anchors.fill: parent; radius: 20; color: "#ffffff"; NumberAnimation on opacity { from: 0.8; to: 1; duration: 4000 } }
}
"""
SIGNS = ("Context is lost", "Failed to make context current", "device lost", "Failed to create RHI", "Failed to initialize graphics", "could not create", "Failed to create")
fallen = []


def fall(why):
    if fallen or SOFT:
        return
    fallen.append(why)
    print(f"{time.monotonic() - BEGAN:.2f} s: {why!r}, starting again in software", flush=True)
    os.environ.pop("__EGL_VENDOR_LIBRARY_FILENAMES", None)
    os.execve(sys.executable, [sys.executable, *sys.argv], {**os.environ, "PROBE_SOFT": "1", "PROBE_BEGAN": str(time.monotonic())})


class Ear(QtCore.QObject):
    heard = QtCore.Signal(str)


def listen(kind, context, message):
    print("   qt:", message, flush=True)
    if any(s in message for s in SIGNS):
        ear.heard.emit(message)


app = QtGui.QGuiApplication(["probe"])
ear = Ear()
ear.heard.connect(fall, QtCore.Qt.ConnectionType.QueuedConnection)
QtCore.qInstallMessageHandler(listen)
engine = QtQml.QQmlApplicationEngine()
engine.loadData(QML)
win = engine.rootObjects()[0]
frames = []
direct = QtCore.Qt.ConnectionType.DirectConnection
win.frameSwapped.connect(lambda: frames.append(time.monotonic()), direct)
win.sceneGraphError.connect(lambda e, m: ear.heard.emit(f"scene graph error: {m}"))
if SOFT:
    win.frameSwapped.connect(lambda: len(frames) == 3 and print(f"software frame {time.monotonic() - BEGAN:.2f} s after the restart", flush=True), direct)
win.show()


def destroy():
    """On the thread that draws, between two frames."""
    if fallen or len(frames) < 60 or getattr(destroy, "done", False):
        return
    destroy.done = True
    egl = ctypes.CDLL("libEGL.so.1")
    for name in ("eglGetCurrentDisplay", "eglGetCurrentContext"):
        getattr(egl, name).restype = ctypes.c_void_p
    display, context = egl.eglGetCurrentDisplay(), egl.eglGetCurrentContext()
    egl.eglMakeCurrent(ctypes.c_void_p(display), None, None, None)
    print("destroying the context:", egl.eglDestroyContext(ctypes.c_void_p(display), ctypes.c_void_p(context)), flush=True)


if not SOFT:
    win.afterFrameEnd.connect(destroy, direct)
    # Nothing on the screen for half a second while something should move: that is a loss as well.
    QtCore.QTimer.singleShot(700, lambda: frames or fall("no frame"))
QtCore.QTimer.singleShot(2500, lambda: (print("frames", len(frames), "backend", "software" if SOFT else "opengl", "fallen", fallen, flush=True), os._exit(0)))
app.exec()
