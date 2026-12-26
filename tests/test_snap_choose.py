"""Choosing a region: the numbers, without a screen."""

import time
from dataclasses import dataclass

import pytest

QtCore = pytest.importorskip("PySide6.QtCore")
QtGui = pytest.importorskip("PySide6.QtGui")

from magpie.shot.grab import Window  # noqa: E402

K = QtCore.Qt.Key
SHIFT = int(QtCore.Qt.KeyboardModifier.ShiftModifier.value)


@dataclass
class Shot:
    x: int
    y: int
    width: int
    height: int
    pw: int
    ph: int

    def hex(self, x, y):
        assert 0 <= x < self.pw and 0 <= y < self.ph
        return f"#{x % 256:02x}{y % 256:02x}00"


def shots():
    return [Shot(0, 0, 2048, 1152, 2560, 1440), Shot(2048, 0, 1920, 1080, 1920, 1080)]


#: in the desktop's layout: one on R1, one hanging off its left edge, a floating one over the first, one on R2
WINDOWS = [Window(100, 100, 601, 401, False, 1), Window(-50, 600, 300, 200, False, 2), Window(300, 200, 100, 100, True, 3),
           Window(2148, 50, 500, 300, False, 0)]


@pytest.fixture(scope="module")
def app():
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    return QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])


class Desk:
    def __init__(self, pointer=None, given=None):
        from magpie.snap.choose import Choose

        self.choose = Choose()
        self.chosen, self.whole, self.cancelled, self.copied = [], [], [], []
        self.choose.chosen.connect(lambda i, box: self.chosen.append((i, tuple(box))))
        self.choose.whole.connect(self.whole.append)
        self.choose.cancelled.connect(lambda: self.cancelled.append(True))
        self.choose.copy = lambda text: self.copied.append(text) or True
        self.choose.arm(shots() if given is None else given, WINDOWS, pointer)

    def box(self, n=0):
        side = self.choose.side(n)
        return side.kind, (side.bx, side.by, side.bw, side.bh)

    def key(self, key, pressed=True, index=0, mods=0, auto=False):
        return self.choose.key(index, key, "", mods, pressed, auto)

    def tap(self, key, **how):
        self.key(key, **how)
        self.key(key, False, **how)

    def drag(self, a, b, n=0, mods=0):
        self.choose.press(n, *a, mods)
        self.choose.motion(n, *b, mods)


def test_the_window_under_the_pointer_is_bright_at_once(app):
    desk = Desk(pointer=(2200, 100))
    assert desk.box(1) == (1, (100, 50, 500, 300))
    assert desk.choose.side(1).here and not desk.choose.side(0).here
    assert (desk.choose.side(1).ix, desk.choose.side(1).iy) == (152, 100)
    assert desk.box(0)[0] == 0


def test_native_rounding_at_a_fraction_and_at_one(app):
    desk = Desk()
    desk.drag((10.4, 20.2), (110.6, 220.9))
    assert desk.box() == (2, (13, 25, 125, 251))
    desk.choose.release(0, 110.6, 220.9)
    assert desk.chosen == [(0, (13, 25, 125, 251))]

    desk = Desk()
    desk.drag((10.4, 20.2), (110.6, 220.9), n=1)
    desk.choose.release(1, 110.6, 220.9)
    assert desk.chosen == [(1, (10, 20, 101, 201))]


def test_a_drag_that_leaves_the_monitor_stops_at_its_edge(app):
    desk = Desk()
    desk.drag((2000, 1100), (2300, 1300))
    assert desk.box() == (2, (2500, 1375, 60, 65))
    side = desk.choose.side(0)
    assert (side.px, side.py, side.ix, side.iy) == (2048, 1152, 2559, 1439)
    desk.choose.motion(0, -80, -80)
    assert desk.box() == (2, (0, 0, 2500, 1375))
    desk.choose.leave(0)                               # the button is down: the pointer is still ours
    assert side.here


def test_a_click_takes_the_window_exactly_and_cut_to_the_monitor(app):
    desk = Desk()
    desk.choose.press(0, 50, 650, 0)
    desk.choose.release(0, 51, 651, 0)                 # a pixel of jitter is still a click
    assert desk.chosen == [(0, (0, 750, 312, 250))]
    assert desk.box() == (2, (0, 750, 312, 250))       # exact at once, not sprung to

    desk = Desk()
    desk.choose.press(0, 350, 250, 0)
    desk.choose.release(0, 350, 250, 0)
    assert desk.chosen == [(0, (375, 250, 125, 125))]  # the floating one is on top


def test_a_click_on_nothing_does_nothing(app):
    desk = Desk()
    desk.choose.press(0, 1500, 900, 0)
    desk.choose.release(0, 1502, 901, 0)
    assert desk.chosen == [] and desk.box()[0] == 0 and not desk.choose.dragging


def test_hover_follows_the_pointer_and_goes_with_it(app):
    desk = Desk()
    desk.choose.motion(0, 150, 150)
    assert desk.box() == (1, (125, 125, 751, 501))
    desk.choose.motion(0, 1500, 900)
    assert desk.box()[0] == 0
    desk.choose.motion(0, 150, 150)
    desk.choose.leave(0)
    assert desk.box()[0] == 0 and not desk.choose.side(0).here


def test_the_frame_is_the_selection_from_the_first_pixel(app):
    desk = Desk()
    desk.choose.press(0, 150, 150, 0)
    assert desk.box()[0] == 1 and desk.choose.dragging  # what a click would take stays bright
    desk.choose.motion(0, 150.8, 150.8, 0)
    assert desk.box() == (2, (188, 188, 0, 0)) or desk.box() == (2, (188, 188, 1, 1))


def test_space_moves_and_shift_squares(app):
    desk = Desk()
    desk.drag((800, 800), (900, 850))
    desk.key(K.Key_Space)
    desk.choose.motion(0, 940, 870)
    assert desk.box() == (2, (1050, 1025, 125, 63))     # 840,820 to 940,870
    desk.key(K.Key_Space, False)
    desk.choose.motion(0, 960, 870, SHIFT)
    assert desk.box() == (2, (1050, 1025, 150, 150))
    desk.key(K.Key_Shift, False)                       # let go without moving: no longer square
    assert desk.box() == (2, (1050, 1025, 150, 63))
    desk.key(K.Key_Shift)
    assert desk.box() == (2, (1050, 1025, 150, 150))


def test_arrows_move_the_dragged_corner_by_native_pixels(app):
    desk = Desk()
    desk.drag((800, 800), (900, 900))
    desk.key(K.Key_Right)
    desk.key(K.Key_Down, mods=SHIFT)
    desk.key(K.Key_Down, mods=SHIFT, auto=True)
    assert desk.box() == (2, (1000, 1000, 126, 145))
    desk.choose.release(0, 900, 900)
    assert desk.chosen == [(0, (1000, 1000, 126, 145))]
    assert not Desk().key(K.Key_Left)                   # nothing dragged: not ours


def test_c_copies_the_colour_under_the_pointer(app):
    desk = Desk(pointer=(10, 20))
    assert desk.key(K.Key_C)
    assert desk.copied == ["#0c1900"] and desk.choose.side(0).flash == "copied #0c1900"
    desk.drag((10, 20), (30, 40))
    desk.key(K.Key_C)
    assert len(desk.copied) == 1                        # not while dragging


def test_enter_takes_the_monitor_of_the_pointer_not_of_the_keyboard(app):
    desk = Desk(pointer=(2500, 500))
    desk.key(K.Key_Return)
    assert desk.whole == []                             # at the release
    desk.key(K.Key_Return, False)
    assert desk.whole == [1]
    desk = Desk()
    desk.tap(K.Key_Enter, index=1)
    assert desk.whole == [1]
    desk = Desk()
    desk.key(K.Key_Return, False)                       # pressed somewhere else
    assert desk.whole == []


def test_escape_cancels_at_the_release(app):
    desk = Desk()
    desk.key(K.Key_Escape)
    assert not desk.cancelled
    desk.key(K.Key_Escape, False)
    assert desk.cancelled


def test_a_monitor_without_a_picture(app):
    desk = Desk(pointer=(10, 10), given=[None, shots()[1]])
    desk.choose.motion(0, 10, 10)
    desk.choose.press(0, 10, 10, 0)
    desk.choose.release(0, 50, 50, 0)
    desk.tap(K.Key_Return, index=0)
    assert desk.chosen == [] and desk.whole == []
    desk.tap(K.Key_Return, index=1)
    assert desk.whole == [1]


def test_disarm_forgets_everything(app):
    desk = Desk(pointer=(150, 150))
    desk.drag((150, 150), (200, 200))
    desk.choose.disarm()
    assert desk.box()[0] == 0 and not desk.choose.dragging and not desk.choose.hint
    assert not desk.key(K.Key_Escape)
    desk.choose.motion(0, 10, 10)
    assert not desk.choose.side(0).here


def test_the_hint_waits_and_goes_at_the_first_key(app):
    desk = Desk(pointer=(1500, 900))
    assert desk.choose._idle.isActive() and not desk.choose.hint
    desk.choose.motion(0, 1500, 900)
    desk.choose.motion(0, 1503, 902)
    assert desk.choose._idle.isActive()                 # jitter is not doing something
    desk.choose._idle.timeout.emit()
    assert desk.choose.hint
    desk.key(K.Key_Space)
    assert not desk.choose.hint and not desk.choose._idle.isActive()
    desk = Desk(pointer=(1500, 900))
    desk.choose.motion(0, 1500, 900)
    desk.choose.motion(0, 1600, 900)
    assert not desk.choose._idle.isActive()             # somebody who is busy is not told


def test_a_pointer_event_costs_next_to_nothing(app):
    desk = Desk()
    desk.choose.press(0, 100, 100, 0)
    best = 1.0
    for _ in range(3):
        begin = time.perf_counter()
        for n in range(1000):
            desk.choose.motion(0, 100 + n % 700, 100 + n % 400, 0)
        best = min(best, (time.perf_counter() - begin) / 1000)
    print(f"{best * 1e6:.0f} us per event")
    assert best < 0.0003
