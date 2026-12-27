"""Delivery and what the preview keeps count of. No display: the surfaces are left out, the flight and the drag are checked in the nested desktop
(tests/rig/shot/finish_check.py)."""
import os
import subprocess
import threading
import time
import wave
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cairo  # noqa: E402
import pytest  # noqa: E402
import shiboken6  # noqa: E402
from PySide6 import QtCore, QtGui  # noqa: E402

from magpie import sounds  # noqa: E402
from magpie.shot import output  # noqa: E402
from magpie.snap import finish  # noqa: E402
from magpie.store import Store  # noqa: E402

NOW = datetime(2026, 3, 5, 14, 32, 7)


@pytest.fixture(scope="module")
def app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])


@pytest.fixture
def config(tmp_path, monkeypatch):
    monkeypatch.setattr(output, "_is_usable", lambda root, is_mount: "gone" not in str(root))
    return SimpleNamespace(shots_root=tmp_path / "shots", shots_fallback=tmp_path / "fallback", store=tmp_path / "store", shot_sound=True)


def surface(width=64, height=48, red=0.2):
    made = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    context = cairo.Context(made)
    context.set_source_rgb(red, 0.5, 0.7)
    context.paint()
    return made


def job(data=b"png"):
    made = finish.Job(1)
    made.png = data
    return made


def test_clipboard_before_the_file(config):
    order = []
    made = finish.Job(1)
    finish.deliver(made, surface(), clip=lambda data: order.append(("clipboard", made.path, data[:4])))
    finish.write(made, config, NOW, say=lambda *a: order.append(a), tell=lambda s: order.append(s))
    assert order == [("clipboard", None, b"\x89PNG")]
    assert made.path.read_bytes() == made.png and made.saved.is_set()
    assert made.stamps["encoded"] <= made.stamps["clipboard"] <= made.stamps["file"]
    store = Store(config.store)
    assert store.db.execute("select count(*) from entry").fetchone()[0] == 1


def test_a_missing_drive_is_said(config, tmp_path):
    config.shots_root = tmp_path / "gone"
    told = []
    made = job()
    finish.write(made, config, NOW, say=lambda *a: told.append(a), tell=told.append)
    assert made.path.parent.parent == config.shots_fallback
    assert told == [output.Saved(made.path, True)]


def test_a_failed_clipboard_still_writes_and_says_so(config):
    told = []

    def clip(_data):
        raise OSError("no wl-copy")

    made = finish.Job(1)
    finish.deliver(made, surface(), clip=clip)
    finish.write(made, config, NOW, say=lambda *a: told.append(a), tell=told.append)
    assert made.path.is_file()
    assert told[0][0] == "Screenshot not saved cleanly" and "clipboard failed" in told[0][1]


def test_a_failed_write_is_said(config, tmp_path):
    (tmp_path / "shots").write_text("a file where a folder should be")
    told = []
    made = job()
    finish.write(made, config, NOW, say=lambda *a: told.append(a), tell=told.append)
    assert told[0][0] == "Screenshot not saved cleanly" and made.saved.is_set() and made.path is None


def test_the_flag_of_a_test_is_touched_instead_of_the_desktops(tmp_path, monkeypatch):
    monkeypatch.setenv("MAGPIE_QUIET", str(tmp_path / "quiet"))
    ran = []
    finish.copy(b"data", run=lambda *a, **k: ran.append((a, k)))
    assert (tmp_path / "quiet").exists()
    assert ran[0][0][0] == ["wl-copy", "--type", "image/png"] and ran[0][1]["input"] == b"data"


#: Every Finish a test made. None may outlive it: its timers and its connections to the application would run in somebody else's test.
MADE = []


@pytest.fixture(autouse=True)
def none_is_left():
    yield
    while MADE:
        made = MADE.pop()
        made.wait()
        shiboken6.delete(made)


def new_finish():
    MADE.append(finish.Finish(None, SimpleNamespace(), SimpleNamespace(_motion=False)))
    return MADE[-1]


def make(app, monkeypatch, config, clipped, played):
    """A Finish without any surface."""
    monkeypatch.setattr(finish, "load", lambda: config)
    monkeypatch.setattr(finish.sounds, "play", lambda name, player: played.append(name))
    monkeypatch.setattr(finish, "copy", clipped.append)
    monkeypatch.setattr(finish, "deliver", lambda j, s, original=finish.deliver: original(j, s, clip=clipped.append))
    made = new_finish()
    made._map = lambda *a, **k: None
    return made


def renderer(red):
    picture = surface(red=red)
    return SimpleNamespace(width=64, height=48, export_surface=lambda items: picture)


STAGE = SimpleNamespace(screen=None, dpr=1.0)


def test_several_saves_in_a_row_are_all_kept_in_order(app, monkeypatch, config):
    clipped, played = [], []
    made = make(app, monkeypatch, config, clipped, played)
    start = time.perf_counter()
    for red in (0.1, 0.5, 0.9):
        made.go(renderer(red), [], STAGE, None)
    assert time.perf_counter() - start < 0.2
    made.wait()
    assert not made.busy()
    files = sorted(config.shots_root.rglob("*.png"), key=lambda f: f.stat().st_mtime_ns)
    assert len(files) == 3 and [f.read_bytes() for f in files] == clipped
    assert len(set(clipped)) == 3
    time.sleep(0.05)
    assert played == ["shutter"] * 3


def test_the_click_can_be_off(app, monkeypatch, config):
    config.shot_sound = False
    clipped, played = [], []
    made = make(app, monkeypatch, config, clipped, played)
    made.go(renderer(0.3), [], STAGE, None)
    made.wait()
    assert played == [] and len(clipped) == 1


def test_a_picture_that_cannot_be_painted_is_said_and_the_next_one_works(app, monkeypatch, config):
    clipped, told = [], []
    made = make(app, monkeypatch, config, clipped, [])
    monkeypatch.setattr(finish, "alarm", lambda *a: told.append(a))
    broken = SimpleNamespace(width=64, height=48, export_surface=lambda items: 1 / 0)
    made.go(broken, [], STAGE, None)
    made.wait()
    made.go(renderer(0.3), [], STAGE, None)
    made.wait()
    assert told[0][0] == "Screenshot not saved cleanly" and len(clipped) == 1 and not made.busy()


class Win:
    def __init__(self):
        self.said = {}

    def setProperty(self, name, value):
        self.said[name] = value


def uploaded(app, monkeypatch, curl):
    """What the card says after `curl` answered, with the upload button pressed."""
    ran, told = [], []
    monkeypatch.setattr(finish, "copy", lambda data, kind: ran.append((data, kind)))
    monkeypatch.setattr(finish, "alarm", lambda *a: told.append(a))
    made = new_finish()
    win = Win()
    made.card = SimpleNamespace(up=True, win=win, show=lambda on: None)
    made.curl = curl
    made.job.path = Path("/nowhere/a.png")
    made.job.saved.set()
    made.upload()
    assert win.said["status"] == "Uploading…" and made.busy()
    end = time.monotonic() + 3
    while made.busy() and time.monotonic() < end:
        app.processEvents(QtCore.QEventLoop.ProcessEventsFlag.AllEvents, 20)
    return win.said["status"], ran, told


def test_an_upload_puts_the_link_in_the_clipboard(app, monkeypatch):
    status, ran, _ = uploaded(app, monkeypatch, lambda *a, **k: subprocess.CompletedProcess(a, 0, "https://files.example/x.png\n", ""))
    assert status == "Link copied" and ran == [(b"https://files.example/x.png", "text/plain;charset=utf-8")]


def test_an_upload_that_fails_says_so(app, monkeypatch):
    status, ran, told = uploaded(app, monkeypatch, lambda *a, **k: subprocess.CompletedProcess(a, 7, "", "no route"))
    assert status == "Upload failed" and ran == [] and told == []


@pytest.mark.parametrize("size,dpr", [((2560, 1440), 1.25), ((2320, 80), 1.25), ((240, 1200), 1.25), ((40, 30), 1.0), ((1, 1), 1.5), ((5000, 2000), 2.0)])
def test_the_corner_is_on_whole_pixels_and_never_enlarges(size, dpr):
    p = finish.layout(*size, dpr)
    for name in ("cw", "ch", "px", "py", "pw", "ph"):
        assert abs(p[name] * dpr - round(p[name] * dpr)) < 1e-6, name
    for side in ("ww", "wh"):
        assert p[side] == int(p[side]) and abs(p[side] * dpr - round(p[side] * dpr)) < 1e-6
    assert p["pw"] <= finish.ROOM[0] + 1 and p["ph"] <= finish.ROOM[1] + 1
    assert p["pw"] <= max(size[0] / dpr, 1) + 1 / dpr and p["ph"] <= max(size[1] / dpr, 1) + 1 / dpr
    assert p["cw"] >= finish.LEAST[0] - 1 and p["ch"] >= finish.LEAST[1] - 1
    assert p["cx"] + p["cw"] == pytest.approx(p["ww"] - finish.EDGE) and p["cy"] + p["ch"] == pytest.approx(p["wh"] - finish.EDGE)


def test_the_shutter_is_short_and_quieter_than_the_copy_note():
    def measure(name):
        with wave.open(str(sounds.file(name))) as w:
            frames = memoryview(w.readframes(w.getnframes())).cast("h").tolist()
            return len(frames) / w.getframerate(), max(map(abs, frames)), (sum(v * v for v in frames) / len(frames)) ** 0.5

    seconds, peak, rms = measure("shutter")
    _, their_peak, their_rms = measure("copy")
    assert "shutter" in sounds.SOUNDS
    assert seconds <= 0.09 and peak < their_peak and rms < their_rms


def test_hide_now_reports_true_while_dragging_after_card_hid(app, monkeypatch):
    cancelled = []
    monkeypatch.setattr(finish.QtGui.QDrag, "cancel", staticmethod(lambda: cancelled.append(True)))
    made = new_finish()
    win = Win()
    win.setMask = lambda *_a: None
    card = SimpleNamespace(up=True, win=win, show=lambda on: setattr(card, "up", on))
    made.card = card
    made._dragging = True
    made.dragLeft()
    assert not card.up
    assert made.hide_now() is True
    assert cancelled == [True] and not made._dragging


def test_drag_stops_dismiss_fade(app, monkeypatch):
    made = new_finish()
    win = Win()
    win.setMask = lambda *_a: None
    card = SimpleNamespace(up=True, win=win, show=lambda on: setattr(card, "up", on))
    made.card = card
    made.job.png = b"\x89PNG\r\n\x1a\n"
    made.job.encoded.set()
    made.job.saved.set()

    class FakeDrag:
        def __init__(self, *_a):
            pass

        def setMimeData(self, *_a):
            pass

        def setPixmap(self, *_a):
            pass

        def setHotSpot(self, *_a):
            pass

        def exec(self, *_a):
            assert not made._bye.isActive() and win.said["gone"] is False
            return QtCore.Qt.DropAction.IgnoreAction

    monkeypatch.setattr(finish.QtGui, "QDrag", FakeDrag)
    made.dismiss()
    assert made._bye.isActive() and win.said["gone"] is True
    made._drag()
    assert not made._bye.isActive() and win.said["gone"] is False


def test_a_new_screenshot_while_the_last_is_still_painting_loses_neither(app, monkeypatch, config):
    """The next key press calls hide_now() and saves again while the first picture has not even been painted."""
    clipped, gate = [], threading.Event()
    made = make(app, monkeypatch, config, clipped, [])
    slow = renderer(0.1)
    slow.export_surface = lambda items, paint=slow.export_surface: (gate.wait(5), paint(items))[1]
    made.go(slow, [], STAGE, None)
    first = made.job
    made.hide_now()
    made.go(renderer(0.9), [], STAGE, None)
    second = made.job
    assert made.busy() and not first.saved.is_set()
    gate.set()
    made.wait()
    assert first.path and second.path and first.path != second.path
    assert first.path.read_bytes() == first.png and second.path.read_bytes() == second.png and first.png != second.png
    assert clipped == [first.png, second.png]                # the later one is what gets pasted
