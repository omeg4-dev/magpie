"""What one frame of drawing an arrow costs in Painter._pieces, in CPU time of the thread, without a compositor: the same growing arrow
with the painting sheet as marks.py makes it, and with one made once at the picture's size. Load on the machine hardly moves CPU time.

    PYTHONPATH=src QT_QPA_PLATFORM=offscreen python3 tests/rig/shot/measure_arrow.py
"""
import statistics
import time

import cairo
from PySide6 import QtGui

from magpie.shot import model
from magpie.shot.render import Renderer
from magpie.snap import marks

app = QtGui.QGuiApplication(["measure-arrow"])


class Sink:
    def put(self, key, image):
        return key

    def drop(self, prefix):
        pass


def run(w, h, presized):
    painter = marks.Painter(Sink())
    painter.reset(Renderer(cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)))
    if presized:
        painter._sheet = painter._image(w, h)
    real, made = painter._image, [0]

    def counted(a, b):
        made[0] += 1
        return real(a, b)

    painter._image = counted
    took = []
    for i in range(1, 241):
        end = (200 + i * (w - 400) / 240, 100 + i * (h - 200) / 240)
        item = model.Arrow((200.0, 100.0), end, id=1)
        t = time.thread_time()
        painter.paint(item, 1.0, (w, h), (0, 0, w, h), None, ("a", i), True)
        took.append((time.thread_time() - t) * 1000)
    took.sort()
    return f"median {statistics.median(took):.2f} p95 {took[int(len(took) * .95)]:.2f} worst {took[-1]:.2f} ms, {made[0]} images made"


for w, h in ((1920, 1080), (2560, 1440)):
    for presized in (False, True):
        print(f"{w}x{h} {'sheet made once' if presized else 'as it is       '}: {run(w, h, presized)}")
