"""Probe 3: does the card grow from the list to the wall without a late frame or an edge that jumps back?

    tests/rig/window/run.sh probes/grow.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.update(QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1", QSG_RHI_BACKEND="opengl")
from measure import spread  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml, QtQuick  # noqa: E402, F401
from watch import Watch  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    id: win
    width: 1552; height: 972; color: "transparent"
    property bool wide: false
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
    LayerShell.Window.margins.left: 248
    LayerShell.Window.margins.top: 88
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    Rectangle {
        anchors.centerIn: parent; radius: 20; color: "#ffffff"; clip: true
        width: win.wide ? 1480 : 1040; height: win.wide ? 900 : 688
        Behavior on width { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        Behavior on height { NumberAnimation { duration: 180; easing.type: Easing.OutCubic } }
        Grid { columns: 8; spacing: 8; padding: 16; Repeater { model: 48; Rectangle { required property int index; width: 160; height: 120; radius: 8; color: Qt.hsva(index / 48, 0.25, 0.95, 1) } } }
    }
}
"""
app = QtGui.QGuiApplication(["probe"])
engine = QtQml.QQmlApplicationEngine()
engine.loadData(QML)
win = engine.rootObjects()[0]
now, shown = time.perf_counter, []
win.frameSwapped.connect(lambda: shown.append(now() * 1e3), QtCore.Qt.ConnectionType.DirectConnection)


def pump(s):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(s * 1000), loop.quit)
    loop.exec()


win.setMask(QtGui.QRegion(256, 142, 1040, 688))
win.show()
pump(0.6)
k, y = 1.25, (88 + 486) * 1.25
right = [((248 + 776 + 520 + i * 2) * k, y) for i in range(0, 112)]                 # from the small edge to the large one
gaps, back, steps = [], 0, []
for turn in range(10):
    wide = turn % 2 == 0
    watch = Watch(2, (0, 0, 2560, 1440), right)
    shown.clear()
    if wide:
        win.setMask(QtGui.QRegion(36, 36, 1480, 900))
    win.setProperty("wide", wide)
    pump(0.35)
    if not wide:
        win.setMask(QtGui.QRegion(256, 142, 1040, 688))
    gaps += [b - a for a, b in zip(shown, shown[1:]) if b - a < 100]
    edge = [sum(c != "ff00ff" for c in colours) for _, _, colours in watch.frames()]
    order = edge if wide else [-e for e in edge]
    back += sum(b < a for a, b in zip(order, order[1:]))
    steps.append(len(edge))
    pump(0.1)
print(f"growing and shrinking 10 times: interval {spread(gaps)}, edge moved back {back} times in {sum(steps)} captured frames", flush=True)
os._exit(0)
