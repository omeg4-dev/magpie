"""Probe 1: can a wall of 3,200 pictures scroll at 180 Hz, and with which renderer?

    PROBE_RENDERER=software|gl|vulkan  tests/rig/window/run.sh probes/wall.py [speed in px per frame]
"""

import json
import os
import sys
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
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

from measure import memory, spread  # noqa: E402
from PIL import Image, ImageChops, ImageDraw  # noqa: E402
from PySide6 import QtCore, QtGui, QtQml, QtQuick  # noqa: E402

from magpie.store import Store  # noqa: E402

planted = Path(os.environ["MAGPIE_CONFIG"]).parent
SPEED = float(sys.argv[1]) if len(sys.argv) > 1 else 26
QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    id: win
    width: 1480; height: 900; color: "transparent"
    LayerShell.Window.scope: "magpie-window"
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityNone
    property var tiles: JSON.parse(back.layout)
    property real dpr: back.dpr
    property int first: 0
    property int step: 0
    signal frame()
    Rectangle { anchors.fill: parent; radius: 20; color: "#121314"; border.color: "#3a3b3c" }
    function rowAt(y) { let a = 0, b = tiles.length - 1; while (a < b) { const m = (a + b) >> 1; if (tiles[m][1] + tiles[m][3] < y) a = m + 1; else b = m } return a }
    Item {
        id: view
        x: 64; y: 64; width: 1396; height: 820; clip: true
        property real contentY: 0
        onContentYChanged: win.first = win.rowAt(contentY - 120)
        Item {
            y: -Math.round(view.contentY * win.dpr) / win.dpr
            Repeater {
                model: 72
                Rectangle {
                    id: tile
                    required property int index
                    readonly property int at: win.first + ((index - win.first % 72) + 72) % 72
                    readonly property var t: at < win.tiles.length ? win.tiles[at] : null
                    property string key: ""
                    visible: t !== null
                    x: t ? t[0] : 0; y: t ? t[1] : 0; width: t ? t[2] : 0; height: t ? t[3] : 0
                    color: "#1b1c1e"; radius: 8
                    onAtChanged: { key = ""; back.want(index, at) }
                    Component.onCompleted: back.want(index, at)
                    Connections { target: back; function onReady(slot, at, key) { if (slot === tile.index && at === tile.at) tile.key = key } }
                    Image { source: tile.key; asynchronous: false; cache: false; anchors.fill: parent; smooth: false }
                }
            }
        }
    }
    FrameAnimation {
        running: back.running
        property real way: 1
        onTriggered: {
            const top = win.tiles[win.tiles.length - 1][1] - 600
            let y = view.contentY + way * back.speed
            if (y > top) { y = top; way = -1 } else if (y < 0) { y = 0; way = 1 }
            view.contentY = y
        }
    }
}
"""


class Made(QtQuick.QQuickImageProvider):
    def __init__(self):
        super().__init__(QtQuick.QQuickImageProvider.ImageType.Image)
        self.kept = OrderedDict()

    def requestImage(self, name, size, wanted):
        return self.kept.get(name) or QtGui.QImage()


class Back(QtCore.QObject):
    ready = QtCore.Signal(int, int, str)
    arrived = QtCore.Signal(int, int, str, QtGui.QImage)
    changed = QtCore.Signal()

    def __init__(self, dpr):
        super().__init__()
        self._dpr, self._running = dpr, False
        self.store = Store(planted / "store")
        self.rows = self.store.db.execute("SELECT id, sha256, path FROM entry WHERE source='screenshot' ORDER BY last_seen_ms DESC").fetchall()
        with ThreadPoolExecutor(12) as pool:
            sizes = list(pool.map(lambda r: Image.open(r["path"]).size, self.rows))
        self.boxes = self._lay(sizes)
        self.made, self.pool, self.slots = Made(), ThreadPoolExecutor(6), {}
        self.cache = planted / "mezzanine"
        self.cache.mkdir(exist_ok=True)
        self.arrived.connect(self._take, QtCore.Qt.ConnectionType.QueuedConnection)

    def _lay(self, sizes, width=1396, target=176, gap=8):
        d, out, row, y = self._dpr, [], [], 0
        full, goal, space = round(width * d), round(target * d), round(gap * d)

        def flush(last):
            nonlocal y, row
            total = sum(row)
            h = goal if last else round((full - space * (len(row) - 1)) / total)
            x = 0
            for i, q in enumerate(row):
                w = round(q * h) if last or i < len(row) - 1 else full - x
                out.append((x, y, w, h))
                x += w + space
            y, row = y + h + space, []

        for w, h in sizes:
            row.append(min(3.4, max(0.62, w / h)))
            if sum(row) * goal + space * (len(row) - 1) >= full:
                flush(False)
        if row:
            flush(True)
        return out

    layout = QtCore.Property(str, lambda self: json.dumps([[v / self._dpr for v in b] for b in self.boxes]), constant=True)
    dpr = QtCore.Property(float, lambda self: self._dpr, constant=True)
    speed = QtCore.Property(float, lambda self: SPEED, constant=True)
    running = QtCore.Property(bool, lambda self: self._running, notify=changed)

    @QtCore.Slot(int, int)
    def want(self, slot, at):
        if at >= len(self.rows):
            return
        key = f"{at}"
        self.slots[slot] = at
        if key in self.made.kept:
            self.ready.emit(slot, at, "image://made/" + key)
        else:
            self.pool.submit(self._work, slot, at, key)

    def _work(self, slot, at, key):
        if self.slots.get(slot) != at:
            return
        row, (_, _, w, h) = self.rows[at], self.boxes[at]
        path = self.cache / f"{row['sha256']}.jpg"
        try:
            im = Image.open(BytesIO(path.read_bytes()))
            im.load()
        except OSError:
            im = Image.open(row["path"]).convert("RGB")
            im.thumbnail((1200, 320), Image.Resampling.LANCZOS)
            im.save(path, quality=88, subsampling=0)
        k = min(w / im.width, h / im.height, 1)
        im = im.resize((max(1, round(im.width * k)), max(1, round(im.height * k))), Image.Resampling.LANCZOS).convert("RGBA")
        tile = Image.new("RGBA", (w, h), (27, 28, 30, 255))
        tile.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
        tile.putalpha(mask(w, h, round(8 * self._dpr)))
        r, g, b, a = tile.split()
        tile = Image.merge("RGBA", (*(ImageChops.multiply(c, a) for c in (b, g, r)), a))
        self.arrived.emit(slot, at, key, QtGui.QImage(tile.tobytes(), w, h, w * 4, QtGui.QImage.Format.Format_ARGB32_Premultiplied).copy())

    def _take(self, slot, at, key, image):
        self.made.kept[key] = image
        while len(self.made.kept) > 160:
            self.made.kept.popitem(last=False)
        if self.slots.get(slot) == at:
            self.ready.emit(slot, at, "image://made/" + key)


masks = {}


def mask(w, h, r):
    if (w, h) not in masks:
        big = Image.new("L", (r * 8, r * 8))
        ImageDraw.Draw(big).ellipse((0, 0, r * 8 - 1, r * 8 - 1), fill=255)
        dot, m = big.resize((r * 2, r * 2), Image.Resampling.LANCZOS), Image.new("L", (w, h), 255)
        for x, y, box in ((0, 0, (0, 0, r, r)), (w - r, 0, (r, 0, 2 * r, r)), (0, h - r, (0, r, r, 2 * r)), (w - r, h - r, (r, r, 2 * r, 2 * r))):
            m.paste(dot.crop(box), (x, y))
        if len(masks) > 500:
            masks.clear()
        masks[w, h] = m
    return masks[w, h]


sys.setswitchinterval(0.0005)
app = QtGui.QGuiApplication(["probe"])
back = Back(1.25)
engine = QtQml.QQmlApplicationEngine()
engine.addImageProvider("made", back.made)
engine.rootContext().setContextProperty("back", back)
engine.loadData(QML)
win = engine.rootObjects()[0]
direct = QtCore.Qt.ConnectionType.DirectConnection
now = time.perf_counter
gui, draw, shown, mark = [], [], [], {}
win.afterAnimating.connect(lambda: mark.__setitem__("a", now()), direct)
win.afterSynchronizing.connect(lambda: gui.append((now() - mark.get("a", now())) * 1e3), direct)
win.beforeRendering.connect(lambda: mark.__setitem__("r", now()), direct)
win.afterRendering.connect(lambda: draw.append((now() - mark.get("r", now())) * 1e3), direct)
win.frameSwapped.connect(lambda: shown.append(now()), direct)
win.sceneGraphError.connect(lambda e, m: print("scene graph error", e, m))
win.show()


def run(name, seconds, then):
    for x in (gui, draw, shown):
        x.clear()
    back._running = True
    back.changed.emit()

    def over():
        back._running = False
        back.changed.emit()
        n = min(len(gui), len(draw))
        work = [a + b for a, b in zip(gui[:n], draw[:n])] if KIND != "software" else gui[:n]
        gaps = [(b - a) * 1e3 for a, b in zip(shown, shown[1:])]
        print(f"{KIND:8s} {name:5s} work {spread(work)} interval {spread(gaps)} dropped {sum(g > 8.3 for g in gaps)}", flush=True)
        QtCore.QTimer.singleShot(300, then)

    QtCore.QTimer.singleShot(int(seconds * 1000), over)


def end():
    print(KIND, "dpr", win.devicePixelRatio(), "api", QtQuick.QSGRendererInterface.GraphicsApi(win.rendererInterface().graphicsApi()).name, "memory", memory(os.getpid()),
          "mezzanine MB", round(sum(p.stat().st_size for p in back.cache.iterdir()) / 1e6), "files", len(list(back.cache.iterdir())), flush=True)
    os._exit(0)


QtCore.QTimer.singleShot(900, lambda: run("cold", 6, lambda: run("warm", 6, end)))
app.exec()
