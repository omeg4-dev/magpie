"""Probe 4: a picture dragged out of a layer surface that holds the keyboard, into a Wayland and an X11 window.

    tests/rig/window/run.sh probes/drag.py
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
os.environ.update(QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1", QSG_RHI_BACKEND="opengl")
from pointer import Pointer  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml, QtQuick  # noqa: E402, F401

import invent  # noqa: E402

QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    id: win
    objectName: "win"
    width: 900; height: 600; color: "transparent"
    property bool away: false
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorLeft
    LayerShell.Window.margins.left: 500
    LayerShell.Window.margins.top: 300
    LayerShell.Window.keyboardInteractivity: win.away ? LayerShell.Window.KeyboardInteractivityNone : LayerShell.Window.KeyboardInteractivityExclusive
    Rectangle {
        anchors.fill: parent; color: "#ddeeff"; visible: !win.away
        Rectangle { x: 300; y: 200; width: 300; height: 200; color: "#ff8866"
            DragHandler { target: null; dragThreshold: 8; onActiveChanged: if (active) hand.take() } }
    }
    DropArea { anchors.fill: parent; onExited: hand.left() }
}
"""


PLAIN = os.environ.get("PROBE_PLAIN") == "1"        # the control: the same drag out of an ordinary window
if PLAIN:
    QML = b"\n".join(r for r in QML.splitlines() if b"LayerShell" not in r)


class Hand(QtCore.QObject):
    log = []

    @QtCore.Slot()
    def take(self):
        self.log.append("start")
        QtCore.QTimer.singleShot(0, self.go)

    def go(self):
        data = QtCore.QMimeData()
        png = invent.png(invent.picture(__import__("random").Random(3), 640, 400))
        data.setData("image/png", png)
        data.setUrls([QtCore.QUrl.fromLocalFile("/tmp/example.png")])
        drag = QtGui.QDrag(win)
        drag.setMimeData(data)
        icon = QtGui.QPixmap(120, 75)
        icon.fill(QtGui.QColor("#8866ff"))
        drag.setPixmap(icon)
        self.log.append(str(drag.exec(QtCore.Qt.DropAction.CopyAction)))

    @QtCore.Slot()
    def left(self):
        self.log.append("left")
        if PLAIN:
            return
        if os.environ.get("PROBE_HIDE") == "1":
            win.setVisible(False)
            return
        if os.environ.get("PROBE_KEEPKEYS") != "1":
            win.setProperty("away", True)
        win.setMask(QtGui.QRegion(0, 0, 1, 1))


def hypr(*args):
    return subprocess.run(["hyprctl", *args], capture_output=True, text=True).stdout


app = QtGui.QGuiApplication(["probe"])
app.setQuitOnLastWindowClosed(False)
hand = Hand()
pointer = Pointer()


def pump(s):
    loop = QtCore.QEventLoop()
    QtCore.QTimer.singleShot(int(s * 1000), loop.quit)
    loop.exec()


for platform in sys.argv[1:] or ("wayland", "xcb"):
    out = Path(os.environ["RIG_OUT"]) / f"drop-{platform}.json"
    out.unlink(missing_ok=True)
    # Started by the nested Hyprland itself, so that it gets the nested XWayland's DISPLAY.
    hypr("dispatch", f'hl.dsp.exec_cmd("{sys.executable} {HERE}/target.py {platform} {out}")')
    for _ in range(40):
        pump(0.1)
        client = next((c for c in json.loads(hypr("-j", "clients") or "[]") if c["title"] == f"target-{platform}"), None)
        if client:
            break
    else:
        print(platform, "target did not start")
        continue
    if os.environ.get("PROBE_OTHER") == "1":      # another window had the keyboard before the clipboard opened
        hypr("dispatch", f'hl.dsp.exec_cmd("{sys.executable} {HERE}/target.py wayland /dev/null")')
        pump(1.5)
        clients = json.loads(hypr("-j", "clients"))
        client = next(c for c in clients if c["title"] == f"target-{platform}")
        print("focused before:", json.loads(hypr("-j", "activewindow")).get("title"))
    hand.log.clear()
    engine = QtQml.QQmlApplicationEngine()
    engine.rootContext().setContextProperty("hand", hand)
    engine.loadData(QML)
    win = engine.rootObjects()[0]
    win.show()
    pump(0.6)
    if PLAIN:
        by = {c["title"]: c for c in json.loads(hypr("-j", "clients"))}
        client, own = by[f"target-{platform}"], next(c for t, c in by.items() if not t.startswith("target"))
        fx, fy = own["at"][0] + 450, own["at"][1] + 300
    (x, y), (w, h) = client["at"], client["size"]
    # The target fills the screen behind the window: drop in the middle, where the window still is.
    ends = (950, 600) if x < 940 and x + w > 960 else (x + w / 2, y + h / 2)
    if PLAIN:
        ends = (client["at"][0] + client["size"][0] / 2, client["at"][1] + client["size"][1] / 2)
        pointer.send(f"m {fx} {fy}", "s 60", "d", "s 40", *[q for i in range(1, 31) for q in (f"m {fx + (ends[0] - fx) * i / 30} {fy + (ends[1] - fy) * i / 30}", "s 14")], "s 120", "u", "s 100")
    if os.environ.get("PROBE_BESIDE") == "1":
        ends = (200, 700)
    if os.environ.get("PROBE_OTHER") == "1":
        ends = (client["at"][0] + 150, client["at"][1] + 900)
    lines = ["m 950 600", "s 60", "d", "s 40"] + [q for i in range(1, 15) for q in (f"m {950 - i * 40} 600", "s 12")]
    lines += [q for i in range(1, 11) for q in (f"m {390 + (ends[0] - 390) * i / 10} {600 + (ends[1] - 600) * i / 10}", "s 12")] + ["s 120", "u", "s 100"]
    if not PLAIN:
        pointer.send(*lines)
    QtCore.QTimer.singleShot(6000, lambda: (print(platform, "the drag never ended", hand.log, out.read_text() if out.exists() else "NOTHING dropped", flush=True), os.kill(client["pid"], 15), os._exit(1)))
    pump(2.0)
    keyboard = json.loads(hypr("-j", "activewindow") or "{}").get("title")
    print(f"{platform}: target {client['at']} {client['size']} xwayland={client['xwayland']}; {hand.log}; dropped {out.read_text() if out.exists() else 'NOTHING'}; keyboard then with {keyboard!r}", flush=True)
    win.close()
    win.destroy()
    engine.deleteLater()
    os.kill(client["pid"], 15)
    pump(0.5)
os._exit(0)
