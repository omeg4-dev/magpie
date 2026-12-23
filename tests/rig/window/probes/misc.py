"""Probe 6: an ordinary window beside a layer surface, a D-Bus name with slots, and the fonts as Qt sees them."""

import json
import os
import subprocess
import sys
import faulthandler
import time

os.environ.update(QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1", QSG_RHI_BACKEND="opengl")
faulthandler.enable()
from PySide6 import QtCore, QtDBus, QtGui, QtQml, QtQuick  # noqa: E402, F401


@QtCore.ClassInfo({"D-Bus Interface": "dev.omega.MagpieWindow"})
class Door(QtCore.QObject):
    @QtCore.Slot(str)
    def View(self, mode):
        print(f"View({mode!r}) {time.monotonic() * 1e3 - began:.1f} ms after gdbus started", flush=True)

    @QtCore.Slot(str, result=str)
    def Probe(self, question):
        return question.upper()


QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
QtObject { property list<Window> all: [
    Window { width: 400; height: 300; visible: true; color: "#ffffff"; LayerShell.Window.scope: "magpie-window"; LayerShell.Window.layer: LayerShell.Window.LayerOverlay },
    Window { width: 500; height: 300; visible: true; color: "#224466"; title: "pop"; flags: Qt.FramelessWindowHint }
] }
"""
app = QtGui.QGuiApplication(["magpie"])
app.setDesktopFileName("magpie")
print("dispatcher", app.eventDispatcher().metaObject().className())
bus = QtDBus.QDBusConnection.sessionBus()
door = Door()
print("name", bus.registerService("dev.omega.MagpieWindow"), "object", bus.registerObject("/dev/omega/MagpieWindow", door, QtDBus.QDBusConnection.RegisterOption.ExportAllSlots))
engine = QtQml.QQmlApplicationEngine()
engine.loadData(QML)


def pump(s):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(s * 1000), loop.quit)
    loop.exec()


pump(0.8)
print("clients", [(c["class"], c["title"], c["floating"]) for c in json.loads(subprocess.run(["hyprctl", "-j", "clients"], capture_output=True, text=True).stdout)])
print("layers", [x["namespace"] for m in json.loads(subprocess.run(["hyprctl", "-j", "layers"], capture_output=True, text=True).stdout).values() for v in m["levels"].values() for x in v])
call = ["gdbus", "call", "--session", "--dest", "dev.omega.MagpieWindow", "--object-path", "/dev/omega/MagpieWindow", "--method"]
for args in (["dev.omega.MagpieWindow.View", "clipboard"], ["dev.omega.MagpieWindow.Probe", "hello"], ["org.freedesktop.DBus.Peer.Ping"]):
    began = time.monotonic() * 1e3
    p = subprocess.Popen(call + args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for _ in range(30):
        pump(0.1)
        if p.poll() is not None:
            break
    else:
        p.kill()
    print(args[0], p.communicate()[0].strip(), p.returncode)
for family in ("IBM Plex Sans", "Inter Variable", "FiraCode Nerd Font Mono"):
    for weight in (400, 500, 600):
        f = QtGui.QFont(family)
        f.setWeight(QtGui.QFont.Weight(weight))
        raw = QtGui.QRawFont.fromFont(f)
        print(family, weight, "->", raw.familyName(), raw.styleName(), "nerd glyph", raw.supportsCharacter(0xF08C7))
sys.stdout.flush()
os._exit(0)
