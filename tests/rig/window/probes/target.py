"""A plain window that writes down what is dropped on it. usage: target.py wayland|xcb OUT"""

import json
import os
import sys

os.environ["QT_QPA_PLATFORM"] = sys.argv[1]
for name in ("QT_QPA_PLATFORMTHEME", "QT_STYLE_OVERRIDE", "QT_WAYLAND_SHELL_INTEGRATION"):
    os.environ.pop(name, None)
from PySide6 import QtGui, QtWidgets  # noqa: E402


class Box(QtWidgets.QWidget):
    def __init__(self):
        super().__init__()
        self.setAcceptDrops(True)
        self.setWindowTitle("target-" + sys.argv[1])
        self.setStyleSheet("background: #336655")

    def dragEnterEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        m = e.mimeData()
        image = QtGui.QImage.fromData(m.data("image/png"))
        with open(sys.argv[2], "w") as f:
            json.dump({"formats": m.formats(), "urls": [u.toString() for u in m.urls()], "png": len(m.data("image/png")), "size": [image.width(), image.height()]}, f)
        e.acceptProposedAction()


app = QtWidgets.QApplication(["target"])
app.setDesktopFileName("target-" + sys.argv[1])
box = Box()
box.resize(500, 500)
box.show()
app.exec()
