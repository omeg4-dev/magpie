"""Pulling a picture into another program.

The window holds the keyboard and lies on top of everything, so it has to get out of the way the moment the pointer leaves
it; the drag goes on, because it belongs to the desktop by then and only the data has to stay alive.

An X11 program takes the picture and never says that it is done with it, so the end of a drag may never come. The next
opening ends it.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6 import QtCore, QtGui

from ..store import Store

__all__ = ["pack", "file_for"]


def file_for(store: Store, item) -> Path | None:
    """The picture as a file with a sensible name: programs that only take files need one."""
    known = store.file_for(store.get(item.id))
    if known:
        return Path(known)
    kind = item.mime.partition("/")[2].partition(";")[0].partition("+")[0].strip().lower()
    kind = {"jpeg": "jpg"}.get(kind, kind)
    if not re.fullmatch("[a-z0-9]{1,8}", kind):      # any program can put any type on the clipboard, a path among them
        kind = "bin"
    folder = Path(os.environ.get("XDG_RUNTIME_DIR") or "/tmp") / f"magpie-drag-{os.getuid()}"
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        if folder.is_symlink() or folder.stat().st_uid != os.getuid():
            return None
        for old in folder.iterdir():
            old.unlink(missing_ok=True)
        path = folder / f"picture-{int(item.id)}.{kind}"
        path.write_bytes(store.file_of(item).read_bytes())
    except OSError:
        return None
    return path


def pack(store: Store, item) -> QtCore.QMimeData | None:
    try:
        data = store.file_of(item).read_bytes()
    except OSError:
        return None
    mime = QtCore.QMimeData()
    mime.setData(item.mime.split(";", 1)[0].strip(), data)
    path = file_for(store, item)
    if path is not None:
        mime.setUrls([QtCore.QUrl.fromLocalFile(str(path))])
    return mime


def handle(image: QtGui.QImage, dpr: float, side: int = 180) -> QtGui.QPixmap:
    """What hangs on the pointer: the picture, small enough to see where it goes."""
    small = image.scaled(round(side * dpr), round(side * dpr), QtCore.Qt.AspectRatioMode.KeepAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation)
    pixmap = QtGui.QPixmap.fromImage(small)
    pixmap.setDevicePixelRatio(dpr)
    return pixmap
