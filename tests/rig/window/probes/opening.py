"""Probe 2: what opening costs with each renderer, on the monitor, and what an almost empty window weighs.

    PROBE_RENDERER=software|gl|vulkan [PROBE_KEEP=0|1]  tests/rig/window/run.sh probes/opening.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
KIND = os.environ.get("PROBE_RENDERER", "software")
if KIND == "software":
    os.environ["QT_QUICK_BACKEND"] = "software"
else:
    os.environ["QSG_RHI_BACKEND"] = {"gl": "opengl", "vulkan": "vulkan"}[KIND]
os.environ.update(QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1")
for name in ("QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE"):
    os.environ.pop(name, None)

from measure import cpu, memory, spread  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml, QtQuick  # noqa: E402, F401
from watch import Watch  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    width: 1552; height: 972; color: "transparent"
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityExclusive
    Rectangle {
        anchors.centerIn: parent; width: 1040; height: 688; radius: 20; color: "#121314"
        Column { x: 80; y: 80; spacing: 8
            Repeater { model: 12; Text { required property int index; text: "Could you water the tomatoes on Thursday? The key is under the blue pot " + index
                color: "white"; font.family: "IBM Plex Sans"; font.pixelSize: 14; renderType: Text.NativeRendering } } }
        TextInput { x: 80; y: 30; focus: true; color: "white"; text: "x" }
    }
}
"""
app = QtGui.QGuiApplication(["probe"])
app.setQuitOnLastWindowClosed(False)
engine = QtQml.QQmlApplicationEngine()
engine.loadData(QML)
win = engine.rootObjects()[0]
if os.environ.get("PROBE_KEEP") == "0":
    win.setPersistentGraphics(False)
    win.setPersistentSceneGraph(False)
now = time.perf_counter


def pump(s):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(s * 1000), loop.quit)
    loop.exec()


begin = now()
win.setVisible(True)
pump(0.8)
win.setVisible(False)
pump(0.5)
got = []
for _ in range(8):
    watch = Watch(3, (640, 400, 1300, 760))
    pump(0.05)
    begin = now() * 1e3
    win.setVisible(True)
    pump(0.4)
    seen = [t - begin for t, c, _ in watch.frames() if t > begin and c > 2000]
    got.append(seen[0])
    win.setVisible(False)
    pump(0.3)
pid, before = os.getpid(), cpu(os.getpid())
pump(5)
print(f"{KIND} keep={os.environ.get('PROBE_KEEP', '1')}: on the monitor after {spread(got)} ms; hidden: {(cpu(pid) - before) / 5 * 100:.2f} % CPU, {memory(pid)}", flush=True)
os._exit(0)
