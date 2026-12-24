"""A window behind the window: notes what it is typed, where it is clicked and what is dropped on it. usage: editor.py OUT.json"""
import json
import os
import sys

from PySide6 import QtCore, QtGui, QtWidgets

out, seen = sys.argv[1], {"text": "", "clicks": 0, "active": False, "drop": None}


class Editor(QtWidgets.QPlainTextEdit):
    def note(self):
        seen.update(text=self.toPlainText(), active=self.isActiveWindow())
        with open(out + ".new", "w") as f:
            json.dump(seen, f)
        os.replace(out + ".new", out)                           # in one step: a reader must never find nothing

    def mousePressEvent(self, e):
        seen["clicks"] += 1
        super().mousePressEvent(e)

    def dragEnterEvent(self, e):
        e.acceptProposedAction()

    def dragMoveEvent(self, e):
        e.acceptProposedAction()

    def dropEvent(self, e):
        m = e.mimeData()
        image = QtGui.QImage.fromData(m.data("image/png"))
        seen["drop"] = {"formats": m.formats(), "file": m.hasFormat("text/uri-list"), "size": [image.width(), image.height()]}
        e.acceptProposedAction()


app = QtWidgets.QApplication([])
ed = Editor()
ed.setAcceptDrops(True)
timer = QtCore.QTimer(ed, interval=50, timeout=ed.note)
timer.start()
ed.setWindowFlag(QtCore.Qt.WindowType.FramelessWindowHint)
ed.showMaximized()
app.exec()
