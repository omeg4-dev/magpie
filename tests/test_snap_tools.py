"""The bar next to the cut-out without a screen: which options, where it goes, upscaling, emoji search and recents, late results."""
import os
import time

import cairo
import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6 import QtCore, QtGui  # noqa: E402

from magpie.shot import emoji, output, prefs, upscale  # noqa: E402
from magpie.snap import emojis, tools  # noqa: E402

K = QtCore.Qt.Key


@pytest.fixture(scope="module")
def app():
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])


class Provider:
    def __init__(self):
        self.n = 0

    def put(self, key, image):
        self.n += 1
        return f"image://magpie/made/{key}/{self.n}"


class Board:
    """Exactly the names of the contract that the tools call."""
    picW, picH, cropping = 400, 300, False

    def __init__(self):
        self.calls = []
        self.surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 400, 300)

    def picture(self):
        return self.surface

    def __getattr__(self, name):
        if name in ("finishText", "setTool", "upscaled", "addSticker", "sharpened", "hold"):
            return lambda *args: self.calls.append((name, *args))
        raise AttributeError(name)

    def names(self):
        return [c[0] for c in self.calls]


#: What the worker threads send back to. Only their queued calls are delivered here: processing every event would also fire
#: whatever timers other tests of the suite have left behind.
HEARD: list = []


def deliver():
    for obj in HEARD:
        QtCore.QCoreApplication.sendPostedEvents(obj, QtCore.QEvent.Type.MetaCall)


def wait(until, seconds=5.0):
    end = time.monotonic() + seconds
    while not until() and time.monotonic() < end:
        deliver()
        time.sleep(0.005)
    deliver()
    return until()


@pytest.fixture
def kit(app, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setattr(upscale, "available", lambda: True)
    board = Board()
    t = tools.Tools(board, Provider(), None)
    HEARD[:] = [t, t.emoji_]
    return board, t


# -- which options ----------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("subject, style, colour, size, fill", [
    ("select", 0, 0, 0, 0), ("crop", 0, 0, 0, 0), ("arrow", 1, 1, 1, 0), ("ellipse", 1, 1, 1, 1), ("rect", 0, 1, 1, 1), ("line", 0, 1, 1, 0),
    ("pen", 0, 1, 1, 0), ("highlighter", 0, 1, 1, 0), ("text", 0, 1, 1, 0), ("badge", 0, 1, 1, 0), ("blur", 0, 0, 1, 0), ("pixelate", 0, 0, 1, 0),
    ("redact", 0, 1, 0, 0), ("sticker", 0, 0, 1, 0)])
def test_options_for_each_subject(subject, style, colour, size, fill):
    found = tools.shows(subject)
    assert [found[k] for k in ("style", "colour", "size", "fill")] == [bool(style), bool(colour), bool(size), bool(fill)]
    assert found["any"] == bool(style or colour or size or fill)


# -- where ------------------------------------------------------------------------------------------------------------------------------

SCREENS = ((2048, 1152), (1920, 1080))
BAR, STRIP = (640, 52), 40


def boxes(w, h):
    yield w / 2 - 200, h / 2 - 100, 400, 200
    for x in (0, w - 10):
        for y in (0, h - 10):
            yield x, y, 10, 10
    for x in (0, w - 300):
        for y in (0, h - 200):
            yield x, y, 300, 200
    yield 0, 0, w, h                     # the whole monitor
    yield -500, -300, w + 1000, h + 600  # zoomed far in
    for bottom in range(int(h) - 200, int(h) + 1, 7):
        for top in (0, 40, 70, 100, 110, 400):
            yield 100, top, 500, bottom - top


@pytest.mark.parametrize("screen", SCREENS)
def test_never_off_screen_never_over_the_cut_out_when_there_is_room(screen):
    w, h = screen
    for box in boxes(w, h):
        at = tools.place(box, screen, BAR, STRIP)
        x, y = at["x"], at["y"]
        assert 12 <= x <= w - 12 - BAR[0] and 12 <= y <= h - 12 - BAR[1], box
        assert 12 - 1e-6 <= at["stripY"] <= h - 12 - STRIP + 1e-6, box
        bx, by, bw, bh = box
        room = by + bh + 10 >= 12 and by + bh + 10 + 52 <= h - 12 or by - 62 >= 12 and by - 10 <= h - 12
        covers = not (y + BAR[1] <= by or y >= by + bh or x + BAR[0] <= bx or x >= bx + bw)
        assert not (room and covers), (box, at)
        assert (at["side"] == "inside") == (not room), (box, at)
        # the strip is never between the bar and the screen's edge when it does not fit there
        assert at["stripY"] >= y + BAR[1] if not at["over"] else at["stripY"] + STRIP <= y, box


def test_below_then_above_then_inside():
    screen = (2048, 1152)
    assert tools.place((500, 300, 400, 200), screen, BAR, STRIP)["side"] == "below"
    above = tools.place((500, 700, 400, 440), screen, BAR, STRIP)
    assert above["side"] == "above" and above["over"] and above["y"] == 700 - 10 - 52
    inside = tools.place((0, 0, 2048, 1152), screen, BAR, STRIP)
    assert inside["side"] == "inside" and inside["y"] == 1152 - 12 - 52 and inside["x"] == (2048 - 640) / 2


def test_room_for_the_bar_alone_puts_the_strip_over_the_cut_out_not_off_the_screen():
    at = tools.place((100, 30, 500, 1152 - 30 - 80), (2048, 1152), BAR, STRIP)
    assert at["side"] == "below" and at["over"]


# -- upscaling --------------------------------------------------------------------------------------------------------------------------

def test_what_may_be_upscaled(kit):
    _, t = kit
    assert t.upInfo(400, 300) == {"suggest": True, "fits2": True, "fits4": True}
    assert t.upInfo(1500, 1500) == {"suggest": False, "fits2": True, "fits4": True}
    assert t.upInfo(2000, 2000) == {"suggest": False, "fits2": True, "fits4": False}
    assert t.upInfo(2500, 2000)["fits2"] is False


class Job:
    def __init__(self, result=None, error=None):
        self.value, self.error, self.cancelled = result, error, False

    def cancel(self):
        self.cancelled = True

    def result(self):
        if self.error:
            raise self.error
        return self.value


def start(monkeypatch):
    jobs = []

    def fake(image, factor, on_progress, on_done):
        job = Job(Image.new("RGB", (image.width * factor, image.height * factor)))
        jobs.append((job, factor, on_progress, on_done))
        return job

    monkeypatch.setattr(upscale, "start", fake)
    return jobs


def test_upscale_progress_and_result(kit, monkeypatch):
    board, t = kit
    jobs = start(monkeypatch)
    t.upscale(2)
    job, factor, progress, done = jobs[0]
    assert t._state == "busy" and factor == 2
    progress(0.42)
    assert wait(lambda: t._percent == 42)
    t.upscale(4)
    assert len(jobs) == 1                                            # one at a time
    done(job)
    assert wait(lambda: t._state == "idle")
    name, surface, got = board.calls[-1]
    assert name == "upscaled" and got == 2 and surface.get_width() == 800
    assert t.upInfo(400, 300)["suggest"] is False                    # it has been done


def test_upscale_error_is_one_short_line(kit, monkeypatch):
    board, t = kit
    jobs = start(monkeypatch)
    t.upscale(2)
    job, _, _, done = jobs[0]
    job.error = upscale.UpscaleError("first\n" + "x" * 200)
    done(job)
    assert wait(lambda: t._state == "error")
    assert t._error.startswith("Upscale failed: x") and "\n" not in t._error and len(t._error) <= 80
    assert "upscaled" not in board.names()


def test_a_late_result_for_another_screenshot_is_thrown_away(kit, monkeypatch):
    board, t = kit
    jobs = start(monkeypatch)
    t.upscale(2)
    job, _, progress, done = jobs[0]
    t.opened()
    assert job.cancelled and t._state == "idle"
    progress(0.9)
    done(job)
    deliver()
    assert t._state == "idle" and t._percent == 0 and "upscaled" not in board.names()


def test_drive_missing(kit, monkeypatch):
    _, t = kit
    monkeypatch.setattr(output, "target_path", lambda now, **kw: (kw["fallback"] / "x.png", True))
    t.opened()
    t._ask_where()                                                   # opened() does this a moment later
    assert wait(lambda: t._missing)


# -- emoji ------------------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def picker(kit, monkeypatch):
    board, t = kit
    e = t.emoji_
    if not e.platforms:
        pytest.skip("no emoji font here")
    monkeypatch.setattr(emoji, "cached_sharp", lambda *a, **kw: None)
    monkeypatch.setattr(emoji, "upscale_available", lambda: False)
    return board, t, e


def test_search_and_recents(picker):
    board, t, e = picker
    t.openEmoji()
    assert t._popup == "emoji" and e.group == "Smileys & Emotion" and board.names() == ["finishText"]
    e.search("fire")
    assert "🔥" in e._chars[:3]
    e.choose(e._chars.index("🔥"))
    assert t._popup == ""                                            # closed at once, the sticker follows
    assert wait(lambda: "addSticker" in board.names())
    name, surface, char, platform = next(c for c in board.calls if c[0] == "addSticker")
    assert char == "🔥" and platform == e.platform.id and surface.get_width() == 512
    assert [c[1] for c in board.calls if c[0] == "hold"] == [True, False]
    t.openEmoji()
    assert e.group == emojis.RECENT and e._chars == ["🔥"]
    assert emoji.Recents(prefs.folder() / "emoji-recents.json").items() == ["🔥"]


def test_the_platform_is_remembered(picker):
    _, _, e = picker
    if len(e.platforms) < 2:
        pytest.skip("one font only")
    e.pickPlatform(e.platforms[1].id)
    assert prefs.get("platform") == e.platforms[1].id


def test_sharpening_holds_saving_until_it_lands(picker, monkeypatch):
    board, t, e = picker
    gate = []
    monkeypatch.setattr(emoji, "upscale_available", lambda: True)

    def sharpen(platform, char, root=None):
        while not gate:
            time.sleep(0.005)
        return Image.new("RGBA", (300, 280), (255, 0, 0, 255))

    monkeypatch.setattr(emoji, "sharpen", sharpen)
    t.openEmoji()
    e.choose(0)
    assert wait(lambda: "addSticker" in board.names())
    assert e.sharpening and [c[1] for c in board.calls if c[0] == "hold"] == [True]
    assert board.names().index("hold") < board.names().index("addSticker")
    gate.append(1)
    assert wait(lambda: not e.sharpening)
    assert next(c for c in board.calls if c[0] == "sharpened")[1].get_width() == 300
    assert board.calls[-1] == ("hold", False)


def test_a_sticker_for_an_old_screenshot_is_thrown_away(picker):
    board, t, e = picker
    t.openEmoji()
    e.choose(0)
    t.closed()
    e._worker.submit(lambda: None).result()
    deliver()
    assert "addSticker" not in board.names() and ("hold", False) not in board.calls


def test_thumbnails_are_drawn_on_a_worker(picker):
    _, t, e = picker
    t.openEmoji()
    assert e.thumb("🔥") == ""
    e._flush()                                                       # asked for in one go, a moment later
    assert wait(lambda: e.thumb("🔥") != "")


# -- keys -------------------------------------------------------------------------------------------------------------------------------

def press(t, key, mods=0):
    return t.key(0, int(key), "", mods, True, False), t.key(0, int(key), "", mods, False, False)


def test_escape_closes_more_and_is_eaten(kit):
    _, t = kit
    t.openMore()
    assert press(t, K.Key_Escape) == (True, True) and t._popup == ""
    assert press(t, K.Key_Escape) == (False, False)                  # now it belongs to the board


def test_any_other_key_closes_more_and_means_what_it_means(kit):
    _, t = kit
    t.openMore()
    assert t.key(0, int(K.Key_Shift), "", 0, True, False) is False and t._popup == "more"
    assert t.key(0, int(K.Key_A), "a", 0, True, False) is False and t._popup == ""


def test_the_picker_keeps_the_keys_and_what_the_board_asks_for(kit):
    _, t = kit
    t.asked("emoji")
    assert press(t, K.Key_A) == (True, True)
    assert press(t, K.Key_Escape) == (True, True) and t._popup == ""
    t.asked("more")
    assert t._popup == "more"


# -- previews ---------------------------------------------------------------------------------------------------------------------------

def test_previews_are_drawn_once_per_colour(kit):
    _, t = kit
    first = t.previews("arrow", 0, 1.25)
    assert len(first) == 5 and t.previews("arrow", 0, 1.25) == first and t.previews("arrow", 1, 1.25) != first
    image = tools.preview("ellipse", "swoosh", 0, 1.25)
    assert (image.width(), image.height()) == (50, 35)
    assert any(image.pixelColor(x, y).alpha() for x in range(50) for y in range(35))
