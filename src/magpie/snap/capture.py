"""Every monitor at once, in the time of one frame, and a picture even when that does not work.

`native/capture.c` copies all monitors into shared memory over one connection kept open. It is built on first use
into the cache. Whenever it cannot deliver a monitor, `grim` does. Hyprland is asked over its socket while the
pixels are copied: the monitors, and the windows and the pointer as they were in that same moment.
"""
from __future__ import annotations

import ctypes
import hashlib
import io
import json
import mmap
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

import cairo
import numpy
from PIL import Image
from PySide6 import QtCore, QtGui

from ..shot import grab
from ..window.app import hyprland

__all__ = ["Shot", "Source", "FakeSource", "compose", "source", "save_fake", "build"]

NATIVE = Path(__file__).with_name("native")
PROTOCOLS = ("ext-foreign-toplevel-list-v1", "ext-image-capture-source-v1", "ext-image-copy-capture-v1")
DEADLINE_MS = 400
GRIM_S = 2.0
_said: set[str] = set()


def _say(what: str) -> None:
    if what not in _said:
        _said.add(what)
        print(f"magpie shot: {what}", file=sys.stderr, flush=True)


@dataclass
class Shot:
    name: str
    x: int                  # logical, in the desktop's layout
    y: int
    width: int
    height: int
    pw: int                 # native
    ph: int
    scale: float
    focused: bool
    workspace: int
    data: object            # pw x ph, 4 bytes per pixel (B, G, R, 255), `stride` bytes per line
    stride: int

    def image(self) -> QtGui.QImage:
        # No copy. The QImage holds on to the buffer, and so to the memory, for as long as anything holds on to it.
        return QtGui.QImage(self.data, self.pw, self.ph, self.stride, QtGui.QImage.Format.Format_RGB32)

    def cut(self, box) -> cairo.ImageSurface:
        x, y, w, h = (int(v) for v in box)
        x, y = max(0, min(x, self.pw - 1)), max(0, min(y, self.ph - 1))
        w, h = max(1, min(w, self.pw - x)), max(1, min(h, self.ph - y))
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        whole = numpy.frombuffer(self.data, numpy.uint32, self.stride // 4 * self.ph).reshape(self.ph, self.stride // 4)
        into = numpy.frombuffer(out.get_data(), numpy.uint32).reshape(h, out.get_stride() // 4)
        numpy.bitwise_or(whole[y:y + h, x:x + w], numpy.uint32(0xFF000000), out=into[:, :w])
        out.mark_dirty()
        return out

    def hex(self, x: int, y: int) -> str:
        return grab.pixel_hex(self.data, self.stride, self.pw, self.ph, x, y)


# -- the library --------------------------------------------------------------------------------------------

class _Out(ctypes.Structure):
    _fields_ = [("name", ctypes.c_char * 64), ("ok", ctypes.c_int32), ("width", ctypes.c_int32), ("height", ctypes.c_int32),
                ("stride", ctypes.c_int32), ("format", ctypes.c_uint32), ("fd", ctypes.c_int32), ("size", ctypes.c_uint64),
                ("serial", ctypes.c_uint64)]


def _libwayland() -> str:
    """The file name of this machine's libwayland-client, which carries its version."""
    ctypes.CDLL("libwayland-client.so.0")
    with open("/proc/self/maps") as maps:
        for line in maps:
            if "/libwayland-client.so" in line:
                return Path(line.split()[-1]).name
    return "?"


def build() -> Path:
    """The compiled library, made now if the cache has none for these sources."""
    sources = [NATIVE / "capture.c", *(NATIVE / f"{p}.xml" for p in PROTOCOLS)]
    digest = hashlib.sha256(_libwayland().encode())
    for path in sources:
        digest.update(path.read_bytes())
    home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "magpie" / "native"
    made = home / digest.hexdigest()[:16]
    if (made / "capture.so").exists():
        return made / "capture.so"
    home.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="build-", dir=home))
    try:
        def run(*command) -> None:
            done = subprocess.run([str(c) for c in command], capture_output=True, text=True, timeout=60)
            if done.returncode:
                raise OSError(f"{command[0]} failed: {done.stderr.strip()[-600:]}")

        code = []
        for name in PROTOCOLS:
            run("wayland-scanner", "client-header", NATIVE / f"{name}.xml", work / f"{name}.h")
            run("wayland-scanner", "private-code", NATIVE / f"{name}.xml", work / f"{name}.c")
            code.append(work / f"{name}.c")
        run(os.environ.get("CC") or "cc", "-O2", "-shared", "-fPIC", f"-I{work}", "-o", work / "capture.so", NATIVE / "capture.c", *code,
            "-lwayland-client")
        try:
            work.rename(made)
        except OSError:                              # someone else was quicker
            if not (made / "capture.so").exists():
                raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return made / "capture.so"


class _Library:
    def __init__(self) -> None:
        self.c = ctypes.CDLL(str(build()))
        self.c.cap_open.restype = ctypes.c_void_p
        self.c.cap_close.argtypes = [ctypes.c_void_p]
        self.c.cap_fd.argtypes = [ctypes.c_void_p]
        self.c.cap_rest.argtypes = [ctypes.c_void_p]
        self.c.cap_grab.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Out), ctypes.c_int, ctypes.c_int]
        self.handle = self.c.cap_open()
        if not self.handle:
            raise OSError("out of memory")
        self.out = (_Out * 16)()
        self.maps: dict[int, mmap.mmap] = {}

    def grab(self) -> dict[str, tuple[int, int, int, mmap.mmap]]:
        """Name of the monitor -> width, height, stride, memory; only those that worked."""
        count = self.c.cap_grab(self.handle, self.out, len(self.out), DEADLINE_MS)
        if count < 0:
            self.maps.clear()
            raise OSError("the compositor cannot capture" if count == -2 else "no answer from the compositor")
        got = {}
        for out in self.out[:count]:
            if not out.ok:
                continue
            memory = self.maps.get(out.serial)
            if memory is None:                       # a mapping of our own: it lasts as long as anyone reads it
                memory = mmap.mmap(out.fd, out.size, mmap.MAP_SHARED | mmap.MAP_POPULATE)
                self.maps[out.serial] = memory
            got[out.name.decode()] = (out.width, out.height, out.stride, memory)
        # Each monitor has two buffers. Older mappings are of a size or a monitor that is gone.
        while len(self.maps) > 2 * max(1, count):
            del self.maps[min(self.maps)]
        return got

    def rest(self) -> None:
        """Both mappings of every buffer give their pages back to the memfd: a monitor's picture was counted twice."""
        if self.handle:
            self.c.cap_rest(self.handle)
        for memory in self.maps.values():
            memory.madvise(mmap.MADV_DONTNEED)

    def close(self) -> None:
        if self.handle:
            self.c.cap_close(self.handle)
            self.handle = None
        self.maps.clear()


# -- without it ---------------------------------------------------------------------------------------------

def _grim(name: str | None) -> tuple[int, int, int, bytearray]:
    command = ["grim", "-t", "ppm", *(["-o", name] if name else []), "-"]
    done = subprocess.run(command, capture_output=True, timeout=GRIM_S)
    if done.returncode or not done.stdout:
        raise grab.GrabError(f"grim failed ({done.returncode}): {done.stderr.decode(errors='replace').strip()}")
    with Image.open(io.BytesIO(done.stdout)) as image:
        w, h = image.size
        return w, h, w * 4, bytearray(image.convert("RGB").tobytes("raw", "BGRX"))


def _grim_all(names: list[str]) -> dict[str, tuple[int, int, int, bytearray]]:
    got, errors = {}, []
    if names:
        with ThreadPoolExecutor(len(names)) as pool:
            for name, job in [(name, pool.submit(_grim, name)) for name in names]:
                try:
                    w, h, stride, data = job.result()
                except (OSError, subprocess.SubprocessError, grab.GrabError, ValueError) as error:
                    errors.append(f"{name}: {error}")
                    continue
                numpy.frombuffer(data, numpy.uint8)[3::4] = 255
                got[name] = (w, h, stride, data)
    if errors:
        print(f"magpie shot: {'; '.join(errors)}", file=sys.stderr, flush=True)
    return got


# -- what Hyprland knows ------------------------------------------------------------------------------------

def _monitors(data) -> list[dict]:
    """Hyprland's answer as the fields of a Shot (without pixels), in its order."""
    out = []
    for item in data if isinstance(data, list) else []:
        try:
            if item.get("disabled", False):
                continue
            pw, ph, scale = int(item["width"]), int(item["height"]), float(item["scale"])
            if int(item.get("transform", 0)) % 2:    # turned on its side: what is seen is upright
                pw, ph = ph, pw
            out.append({"name": str(item["name"]), "x": int(item["x"]), "y": int(item["y"]), "width": round(pw / scale),
                        "height": round(ph / scale), "scale": scale, "focused": bool(item.get("focused", False)),
                        "workspace": int((item.get("activeWorkspace") or {}).get("id", 0) or 0),
                        "special": int((item.get("specialWorkspace") or {}).get("id", 0) or 0)})
        except (KeyError, TypeError, ValueError, ZeroDivisionError):
            continue
    return out


def _windows(clients, monitors: list[dict]) -> list[grab.Window]:
    """The rules of `shot.grab.windows`, and the special workspace that is shown: it lies over the others, so its windows go first."""
    showing = {m["workspace"] for m in monitors if m["workspace"]}
    special = {m["special"] for m in monitors if m.get("special")}
    out = []
    for item in clients if isinstance(clients, list) else []:
        try:
            if not item.get("mapped", True) or item.get("hidden", False):
                continue
            workspace = int(item["workspace"]["id"])
            over = workspace in special
            if not over and showing and workspace not in showing:
                continue
            (x, y), (w, h) = item["at"], item["size"]
            if w <= 0 or h <= 0:
                continue
            floating, rank = bool(item.get("floating")), int(item.get("focusHistoryID", 99))
            if over:                                 # `window_at` takes floating first, then the lowest rank
                rank, floating = rank - (2000 if floating else 1000), True
            out.append(grab.Window(int(x), int(y), int(w), int(h), floating, rank, str(item.get("title", ""))))
        except (KeyError, TypeError, ValueError):
            continue
    return out


class _Asked(threading.Thread):
    def __init__(self) -> None:
        super().__init__(daemon=True)
        self.monitors, self.clients, self.cursor = [], None, None
        self.start()

    def run(self) -> None:
        raw = hyprland("monitors")
        if raw is None:
            return
        self.monitors = _monitors(raw)
        self.clients = hyprland("clients")
        self.cursor = hyprland("cursorpos")


def _point(cursor) -> tuple[int, int] | None:
    return (cursor["x"], cursor["y"]) if isinstance(cursor, dict) and "x" in cursor else None


class Source:
    def __init__(self) -> None:
        self.lib: _Library | None = None
        self._windows: list | None = None
        self._pointer = None
        # Building, and the first two grabs (which allocate both sets of buffers), not at the first key press.
        self._warming = threading.Thread(target=self._warm, daemon=True)
        self._warming.start()

    def _warm(self) -> None:
        try:
            lib = _Library()
        except (OSError, subprocess.SubprocessError, AttributeError) as error:
            _say(f"no quick capture, grim it is ({error})")
            return
        try:
            lib.grab()
            lib.grab()
        except (OSError, ValueError) as error:
            _say(f"quick capture does not work yet ({error})")
        self.lib = lib

    def rest(self) -> None:
        if self.lib is not None and not self._warming.is_alive():
            self.lib.rest()

    def grab(self) -> list[Shot]:
        self._warming.join(timeout=5)
        asked = _Asked()
        got = {}
        if self.lib is not None:
            try:
                got = self.lib.grab()
            except (OSError, ValueError) as error:
                _say(f"quick capture failed, grim instead ({error})")
        asked.join()
        monitors = asked.monitors or self._monitors_by_process()
        missing = []
        for m in monitors:
            have = got.get(m["name"])
            # A size that is not the monitor's (it changed this instant, or it is turned): not to be trusted.
            if have is None or abs(have[0] / m["scale"] - m["width"]) > 1 or abs(have[1] / m["scale"] - m["height"]) > 1:
                missing.append(m["name"])
        if missing:
            if self.lib is not None:
                _say(f"quick capture gave nothing for {', '.join(missing)}, grim instead")
            got.update(_grim_all(missing))
            for name in missing:
                if isinstance(got.get(name, (0, 0, 0, None))[3], mmap.mmap):
                    del got[name]
        shots = []
        for m in monitors:
            if m["name"] in got:
                w, h, stride, data = got[m["name"]]
                shots.append(Shot(m["name"], m["x"], m["y"], m["width"], m["height"], w, h, m["scale"], m["focused"], m["workspace"],
                                  data, stride))
        if not shots:
            raise grab.GrabError("no monitor gave a picture")
        self._windows, self._pointer = _windows(asked.clients, monitors), _point(asked.cursor)
        return shots

    def _monitors_by_process(self) -> list[dict]:
        try:
            done = subprocess.run(["hyprctl", "-j", "monitors"], capture_output=True, text=True, timeout=0.5)
            return _monitors(json.loads(done.stdout))
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise grab.GrabError(f"Hyprland does not say which monitors there are: {error}") from error

    def windows(self, shots) -> list[grab.Window]:
        """As they were when the pictures were taken."""
        return list(self._windows or [])

    def pointer(self) -> tuple[int, int] | None:
        return self._pointer if self._windows is not None else _point(hyprland("cursorpos"))


# -- "all monitors" -----------------------------------------------------------------------------------------

def compose(shots) -> cairo.ImageSurface:
    """One picture of the whole layout, placed and sized as grim does it: every monitor at the largest scale."""
    scale = max(s.scale for s in shots)
    left, top = min(s.x for s in shots), min(s.y for s in shots)
    width = int((max(s.x + s.width for s in shots) - left) * scale)
    height = int((max(s.y + s.height for s in shots) - top) * scale)
    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    canvas = numpy.frombuffer(out.get_data(), numpy.uint32).reshape(height, out.get_stride() // 4)
    canvas[:] = 0xFF000000                           # black where no monitor is
    for s in shots:
        x, y = round((s.x - left) * scale), round((s.y - top) * scale)
        w, h = min(round(s.width * scale), width - x), min(round(s.height * scale), height - y)
        image = s.image()
        if (w, h) != (s.pw, s.ph):
            image = image.scaled(w, h, QtCore.Qt.AspectRatioMode.IgnoreAspectRatio, QtCore.Qt.TransformationMode.SmoothTransformation)
        pixels = numpy.frombuffer(image.constBits(), numpy.uint32).reshape(image.height(), image.bytesPerLine() // 4)
        numpy.bitwise_or(pixels[:h, :w], numpy.uint32(0xFF000000), out=canvas[y:y + h, x:x + w])
    out.mark_dirty()
    return out


# -- a desktop read from files, where nothing can be captured -----------------------------------------------

class FakeSource:
    """`<folder>/layout.json` with `shots` (the fields of a Shot), `windows` and `pointer`, and `<name>.png` per shot."""

    def __init__(self, folder) -> None:
        self.folder = Path(folder)
        self.layout = json.loads((self.folder / "layout.json").read_text())

    def rest(self) -> None:
        pass

    def grab(self) -> list[Shot]:
        shots = []
        for fields in self.layout["shots"]:
            with Image.open(self.folder / f"{fields['name']}.png") as image:
                w, h = image.size
                data = bytearray(image.convert("RGB").tobytes("raw", "BGRX"))
            numpy.frombuffer(data, numpy.uint8)[3::4] = 255
            shots.append(Shot(**{**fields, "pw": w, "ph": h}, data=data, stride=w * 4))
        return shots

    def windows(self, shots) -> list[grab.Window]:
        return [grab.Window(**w) for w in self.layout.get("windows", [])]

    def pointer(self) -> tuple[int, int] | None:
        at = self.layout.get("pointer")
        return tuple(at) if at else None


def save_fake(folder, shots, windows=(), pointer=None) -> None:
    """Writes what a real grab saw, for `FakeSource`."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    fields = []
    for s in shots:
        Image.frombuffer("RGB", (s.pw, s.ph), s.data, "raw", "BGRX", s.stride, 1).save(folder / f"{s.name}.png")
        fields.append({k: getattr(s, k) for k in ("name", "x", "y", "width", "height", "pw", "ph", "scale", "focused", "workspace")})
    layout = {"shots": fields, "windows": [asdict(w) for w in windows], "pointer": list(pointer) if pointer else None}
    (folder / "layout.json").write_text(json.dumps(layout, indent=1))


def source() -> Source | FakeSource:
    fake = os.environ.get("MAGPIE_FAKE_SCREEN")
    return FakeSource(fake) if fake else Source()
