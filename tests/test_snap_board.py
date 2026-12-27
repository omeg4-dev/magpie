"""The editor without a display: every shortcut, pulling edges, crop, text, the pieces of the marks, what goes to the file."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cairo
import pytest
from PySide6 import QtCore, QtGui

from magpie.shot import prefs
from magpie.shot.model import Arrow, Rect, Sticker, Text
from magpie.snap.board import MARK_SIZES, Board
from magpie.snap.provider import Provider

app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication([])
K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
LEFT, MIDDLE = 1, 4
SHIFT, CTRL = M.ShiftModifier.value, M.ControlModifier.value


class Look:
    motion = False


def surface(w, h):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(s)
    ctx.set_source_rgb(0.9, 0.9, 0.9)
    ctx.paint()
    ctx.set_source_rgb(0.1, 0.2, 0.3)
    for x in range(0, w, 37):
        ctx.rectangle(x, 0, 5, h)
    ctx.fill()
    s.flush()
    return s


class Shot:
    pw, ph = 1600, 1000

    def __init__(self):
        self.whole = surface(self.pw, self.ph)

    def cut(self, box):
        x, y, w, h = box
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(out)
        ctx.set_source_surface(self.whole, -x, -y)
        ctx.paint()
        out.flush()
        return out


class Rig:
    def __init__(self, box=(200, 150, 800, 500), dpr=1.0, fitted=False, size=None):
        self.board = Board(Provider(), Look())
        self.shot, self.said = Shot(), []
        for name in ("saved", "cancelled", "asked"):
            getattr(self.board, name).connect(lambda *a, n=name: self.said.append((n, *a)))
        picture = surface(*size) if size else self.shot.cut(box)
        self.board.open(picture, origin=box[:2], room=(1600, 1000), dpr=dpr, shot=None if fitted else self.shot, fitted=fitted)
        self.dpr, self.box = dpr, box

    def key(self, key, mods=0, text=""):
        a = self.board.key(0, int(key), text, mods, True, False)
        b = self.board.key(0, int(key), text, mods, False, False)
        return a or b

    def at(self, x, y):
        """Logical pointer coordinates of a point of the picture."""
        v = self.board.view
        return (v.ox + x * v.scale) / self.dpr, (v.oy + y * v.scale) / self.dpr

    def drag(self, *points, mods=0, screen=False):
        points = [p if screen else self.at(*p) for p in points]
        self.board.press(*points[0], LEFT, mods)
        for p in points[1:]:
            self.board.move(*p, mods)
        self.board.release(*points[-1], mods)

    def kinds(self):
        return [i.kind for i in self.board.doc.items]


@pytest.fixture(autouse=True)
def state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))


@pytest.fixture
def rig():
    return Rig()


@pytest.mark.parametrize("letter, tool", list(zip("valroph tnbxdc".replace(" ", ""), (
    "select arrow line rect ellipse pen highlighter text badge blur pixelate redact crop".split()))))
def test_tool_letters(rig, letter, tool):
    rig.board.setTool("line" if tool != "line" else "pen")
    assert rig.key(getattr(K, "Key_" + letter.upper()), text=letter)
    assert rig.board.tool == tool


def test_the_tool_in_the_hand_is_put_down_by_the_bar(rig):
    rig.board.setTool("rect")
    rig.board.setTool("rect")
    assert rig.board.tool == "select"


@pytest.mark.parametrize("letter, kind, remembered", [("A", "arrow", "arrow_style"), ("O", "ellipse", "circle_style")])
def test_the_same_letter_again_is_the_next_style_and_is_remembered(rig, letter, kind, remembered):
    key = getattr(K, "Key_" + letter)
    rig.key(key)
    first = rig.board.style
    rig.key(key)
    assert rig.board.tool == kind and rig.board.style != first and prefs.get(remembered) == rig.board.style


def test_e_asks_for_emoji(rig):
    rig.key(K.Key_E)
    assert rig.said == [("asked", "emoji")]


def test_u_asks_for_upscale(rig):
    rig.key(K.Key_U)
    rig.key(K.Key_U, SHIFT)
    assert rig.said == [("asked", "upscale2"), ("asked", "upscale4")]


def test_f_fills_boxes_and_rings_only(rig):
    assert not rig.board.fill
    rig.key(K.Key_A)
    rig.key(K.Key_F)
    assert not rig.board.fill
    rig.key(K.Key_R)
    rig.key(K.Key_F)
    assert rig.board.fill
    rig.drag((10, 10), (300, 200))
    assert rig.board.doc.items[0].fill
    rig.key(K.Key_F)
    assert not rig.board.doc.items[0].fill and rig.board.canUndo


def test_digits_are_colours_and_brackets_sizes(rig):
    rig.key(K.Key_A)
    rig.drag((20, 20), (300, 200))
    rig.key(K.Key_5)
    assert rig.board.colour == 4 and rig.board.doc.items[0].color[2] > 0.8
    rig.key(K.Key_BracketRight, text="]")
    assert rig.board.size == 2 and rig.board.doc.items[0].size == MARK_SIZES[2]
    for _ in range(5):
        rig.key(K.Key_BracketLeft, text="[")
    assert rig.board.size == 0


@pytest.mark.parametrize("key", [K.Key_Delete, K.Key_Backspace])
def test_delete_and_backspace(rig, key):
    rig.key(K.Key_R)
    rig.drag((20, 20), (300, 200))
    assert rig.board.canDelete
    rig.key(key)
    assert rig.kinds() == [] and not rig.board.canDelete


def test_arrows_move_the_selected_mark(rig):
    rig.key(K.Key_R)
    rig.drag((20, 20), (300, 200))
    rig.key(K.Key_Right)
    rig.key(K.Key_Down, SHIFT)
    assert rig.board.doc.items[0].p0 == pytest.approx((21, 30))


def test_undo_and_redo_keys(rig):
    rig.key(K.Key_R)
    rig.drag((20, 20), (300, 200))
    rig.key(K.Key_Z, CTRL)
    assert rig.kinds() == []
    rig.key(K.Key_Z, CTRL | SHIFT)
    assert rig.kinds() == ["rect"]
    rig.key(K.Key_Z, CTRL)
    rig.key(K.Key_Y, CTRL)
    assert rig.kinds() == ["rect"]


def test_plus_minus_zero(rig):
    rig.key(K.Key_Plus, text="+")
    assert rig.board.zoom == 115 and not rig.board.atHome and not rig.board.view.at_home
    rig.key(K.Key_Minus, text="-")
    assert rig.board.atHome
    rig.key(K.Key_Equal, text="=")
    rig.key(K.Key_0)
    assert rig.board.atHome and rig.board.frameRect == QtCore.QRectF(200, 150, 800, 500)


def test_space_drag_pans_and_eats_its_release(rig):
    rig.board.key(0, K.Key_Space, " ", 0, True, False)
    assert rig.board.cursor == QtCore.Qt.CursorShape.OpenHandCursor.value
    rig.board.press(400, 300, LEFT, 0)
    rig.board.move(450, 320, 0)
    rig.board.release(450, 320, 0)
    assert rig.board.key(0, K.Key_Space, " ", 0, False, False)
    assert rig.board.frameRect.topLeft() == QtCore.QPointF(250, 170) and rig.kinds() == []


def test_middle_drag_pans(rig):
    rig.board.press(400, 300, MIDDLE, 0)
    rig.board.move(380, 290, 0)
    rig.board.release(380, 290, 0)
    assert rig.board.frameRect.topLeft() == QtCore.QPointF(180, 140)


def test_wheel_zooms_round_the_pointer_and_fingers_slide(rig):
    before = rig.board.view.to_image(500, 300)
    rig.board.wheel(500, 300, 0, 120, 0, 15, 0)                # a notch, as Qt reports it
    assert rig.board.zoom == 115 and rig.board.view.to_image(500, 300) == pytest.approx(before)
    rig.key(K.Key_0)
    rig.board.wheel(500, 300, 0, 26, 0, 3, 0)                  # two fingers
    assert rig.board.zoom == 100 and rig.board.frameRect.y() == 153


def test_enter_saves_on_release_and_escape_cancels(rig):
    assert rig.board.key(0, K.Key_Return, "\r", 0, True, False) and rig.said == []
    rig.board.key(0, K.Key_Return, "\r", 0, False, False)
    rig.key(K.Key_Enter)
    rig.key(K.Key_Escape)
    assert rig.said == [("saved",), ("saved",), ("cancelled",)]


def test_a_release_without_its_press_is_eaten(rig):
    assert rig.board.key(0, K.Key_Return, "\r", 0, False, False)
    assert rig.board.key(0, K.Key_Escape, "", 0, False, False)
    assert rig.said == []


def test_enter_waits_while_held(rig):
    rig.board.hold(True)
    rig.key(K.Key_Return)
    assert rig.said == []
    rig.board.hold(False)
    assert rig.said == [("saved",)]


def test_crop_in_place_and_keys(rig):
    rig.key(K.Key_R)
    rig.drag((300, 200), (500, 350))
    rig.key(K.Key_C)
    rig.drag((100, 50), (700, 450))
    assert rig.board.cropping
    rig.key(K.Key_Escape)
    assert not rig.board.cropping and rig.said == []             # Esc drops the box, not the screenshot
    rig.drag((100, 50), (700, 450))
    rig.key(K.Key_Return)
    assert rig.said == [] and (rig.board.picW, rig.board.picH) == (600, 400)
    assert rig.board.frameRect == QtCore.QRectF(300, 200, 600, 400) and rig.board.atHome
    assert rig.board.doc.items[0].p0 == pytest.approx((200, 150))
    rig.key(K.Key_Z, CTRL)
    assert (rig.board.picW, rig.board.frameRect.x()) == (800, 200) and rig.board.doc.items[0].p0 == pytest.approx((300, 200))


def test_double_click_applies_the_crop(rig):
    rig.key(K.Key_C)
    rig.drag((100, 50), (700, 450))
    rig.board.press(*rig.at(300, 200), LEFT, 0)
    rig.board.doubleClick(*rig.at(300, 200))
    assert (rig.board.picW, rig.board.picH) == (600, 400) and not rig.board.drawing


def test_pulling_an_edge_out_keeps_the_marks_where_they_are_on_the_monitor(rig):
    rig.key(K.Key_R)
    rig.drag((100, 100), (300, 200))
    rig.key(K.Key_V)
    rig.board.selected = None
    rig.board.press(200, 400, LEFT, 0)                          # the left edge
    rig.board.move(80, 420, 0)
    assert rig.board.frameRect == QtCore.QRectF(80, 150, 920, 500) and rig.board.picRect.x() == 200
    rig.board.release(80, 420, 0)
    assert (rig.board.picW, rig.board.picH) == (920, 500) and rig.board.atHome
    assert rig.board.doc.items[0].p0 == pytest.approx((220, 100))
    assert bytes(rig.board.renderer.base.get_data()) == bytes(rig.shot.cut((80, 150, 920, 500)).get_data())
    rig.board.undo()
    assert rig.board.frameRect == QtCore.QRectF(200, 150, 800, 500) and rig.board.doc.items[0].p0 == pytest.approx((100, 100))
    rig.board.redo()
    assert rig.board.picW == 920


def test_pulling_a_corner_in_and_out_again(rig):
    rig.drag((1000, 650), (700, 500), screen=True)
    assert rig.board.frameRect == QtCore.QRectF(200, 150, 500, 350)
    rig.drag((700, 500), (1700, 1200), screen=True)             # the monitor is the limit
    assert rig.board.frameRect == QtCore.QRectF(200, 150, 1400, 850)


def test_pulling_an_edge_over_the_opposite_edge_flips_cleanly(rig):
    rig.board.press(200, 400, LEFT, 0)
    rig.board.move(1150, 400, 0)
    assert rig.board.frameRect == QtCore.QRectF(1000, 150, 150, 500)
    assert rig.board.edges["hot"] == "e"
    rig.board.release(1150, 400, 0)
    assert rig.board.frameRect == QtCore.QRectF(1000, 150, 150, 500)
    rig.board.undo()
    assert rig.board.frameRect == QtCore.QRectF(200, 150, 800, 500)


def test_undo_recolour_syncs_swatch(rig):
    rig.key(K.Key_A)
    rig.drag((20, 20), (300, 200))
    rig.key(K.Key_3)
    assert rig.board.colour == 2
    rig.key(K.Key_Z, CTRL)
    assert rig.board.colour == 0
    rig.key(K.Key_3)
    assert rig.board.colour == 2 and rig.board.doc.items[0].color[1] > 0.7


def test_text_at_bottom_right_edge_stays_inside_picture(rig):
    rig.key(K.Key_T)
    rig.drag((799, 499))
    assert rig.board.editingText
    assert rig.board.editing.x <= rig.board.picW - rig.board.editing.size + 1e-6
    assert rig.board.editing.y <= rig.board.picH - rig.board.editing.h + 1e-6


def test_edges_cannot_be_pulled_with_a_tool_when_zoomed_or_without_a_shot(rig):
    rig.key(K.Key_A)
    rig.drag((200, 400), (100, 400), screen=True)
    assert rig.board.picW == 800 and rig.kinds() == ["arrow"]
    rig.key(K.Key_V)
    rig.board.selected = None
    rig.key(K.Key_Plus, text="+")
    edge = rig.board.frameRect.x()
    rig.drag((edge - 3, 400), (50, 400), screen=True)
    assert rig.board.picW == 800
    small = Rig(fitted=True, size=(3200, 1000))
    r = small.board.frameRect
    small.drag((r.x(), r.center().y()), (r.x() + 50, r.center().y()), screen=True)
    assert small.board.picW == 3200


def test_a_picture_wider_than_the_monitor_is_shown_whole(rig):
    small = Rig(fitted=True, size=(3200, 1000))
    r = small.board.frameRect
    assert r.left() >= 1600 * 0.05 - 1 and r.right() <= 1600 * 0.95 + 1 and r.bottom() <= 1000 - 140 and small.board.atHome
    assert small.board.zoom < 50
    whole = Rig(box=(0, 0, 1600, 1000), fitted=True, size=(1600, 1000))
    assert whole.board.frameRect == QtCore.QRectF(0, 0, 1600, 1000)


def test_text_is_typed_finished_edited_and_dropped_when_empty(rig):
    rig.key(K.Key_T)
    rig.drag((100, 100))
    assert rig.board.editingText
    rig.board.typed("hello\u2028there", 11)
    assert rig.board.doc.items[0].text == "hello\nthere" and rig.board.caret["y"] > rig.board.textMark["y"]
    assert not rig.board.key(0, K.Key_A, "a", 0, True, False)      # typing is the TextEdit's
    assert rig.board.key(0, K.Key_Return, "\r", 0, True, False) and not rig.board.editingText
    assert rig.board.key(0, K.Key_Return, "\r", 0, False, False) and rig.said == []
    rig.board.doubleClick(*rig.at(110, 110))
    assert rig.board.editingText
    rig.board.typed("", 0)
    rig.key(K.Key_Escape)
    assert rig.kinds() == [] and rig.said == []
    rig.board.undo()
    assert rig.kinds() == ["text"]


def test_shift_enter_stays_in_the_text(rig):
    rig.key(K.Key_T)
    rig.drag((100, 100))
    assert not rig.board.key(0, K.Key_Return, "\r", SHIFT, True, False) and rig.board.editingText


def test_a_click_makes_no_arrow_and_shift_makes_a_square(rig):
    rig.key(K.Key_A)
    rig.drag((100, 100), (101, 101))
    assert rig.kinds() == [] and not rig.board.canUndo
    rig.key(K.Key_R)
    rig.drag((100, 100), (300, 160), mods=SHIFT)
    assert rig.board.doc.items[0].bounds()[2:] == pytest.approx((200, 200))


def test_badges_count_and_follow_until_let_go(rig):
    rig.key(K.Key_N)
    rig.drag((100, 100), (150, 120))
    rig.drag((300, 100))
    one, two = rig.board.doc.items
    assert (one.n, two.n) == (1, 2) and (one.x, one.y) == pytest.approx((150, 120))


def test_on_a_scaled_monitor_the_pointer_is_turned_into_native_pixels():
    rig = Rig(dpr=1.25)
    rig.key(K.Key_R)
    rig.drag((200, 160), (400, 240), screen=True)
    assert rig.board.doc.items[0].p0 == pytest.approx((50, 50)) and rig.board.doc.items[0].p1 == pytest.approx((300, 150))


def test_items_are_a_copy(rig):
    rig.key(K.Key_R)
    rig.drag((10, 10), (100, 100))
    kept = rig.board.items()
    rig.key(K.Key_Right)
    rig.board.remove()
    assert len(kept) == 1 and isinstance(kept[0], Rect) and kept[0].p0 == pytest.approx((10, 10))


def test_upscaling_scales_the_marks_and_ends_the_pulling(rig):
    rig.key(K.Key_R)
    rig.drag((100, 100), (200, 200))
    rig.board.upscaled(surface(1600, 1000), 2)
    assert rig.board.doc.items[0].p0 == pytest.approx((200, 200)) and rig.board.info == "1600 × 1000 px, 2× upscaled"
    assert rig.board.picture().get_width() == 1600 and not rig.board.canUndo
    rig.key(K.Key_V)
    rig.board.selected = None
    r = rig.board.frameRect
    rig.drag((r.x(), r.center().y()), (r.x() - 40, r.center().y()), screen=True)
    assert rig.board.picW == 1600


def test_stickers_land_in_the_middle_and_are_sharpened_without_a_step(rig):
    soft, crisp = surface(32, 32), surface(96, 96)
    rig.board.addSticker(soft, "🐦", "apple")
    item = rig.board.doc.items[0]
    assert isinstance(item, Sticker) and (item.x, item.y) == (400, 250) and rig.board.tool == "select" and rig.board.canDelete
    rig.board.undo()
    rig.board.redo()
    rig.board.sharpened(crisp, "🐦", "apple")
    assert rig.board.doc.items[0].surface is crisp
    rig.board.undo()
    assert rig.kinds() == []


def test_a_long_arrow_is_only_painted_where_it_is():
    rig = Rig(box=(0, 0, 1600, 1000))
    rig.key(K.Key_A)
    rig.drag((100, 900), (400, 700), (900, 500), (1500, 100))
    tiles = rig.board.marks.rows[0]["tiles"]
    assert len(tiles) > 2 and sum(t["w"] * t["h"] for t in tiles) < 0.6 * 1400 * 800
    assert isinstance(rig.board.doc.items[0], Arrow)


def test_a_pen_stroke_keeps_the_squares_it_did_not_grow_into(rig):
    rig.key(K.Key_P)
    rig.board.press(*rig.at(10, 10), LEFT, 0)
    for x in range(20, 700, 20):
        rig.board.move(*rig.at(x, 10 + x / 3), 0)
    urls = {(t["x"], t["y"]): t["url"] for t in rig.board.marks.rows[0]["tiles"]}
    rig.board.move(*rig.at(720, 260), 0)
    after = {(t["x"], t["y"]): t["url"] for t in rig.board.marks.rows[0]["tiles"]}
    assert after[(0, 0)] == urls[(0, 0)] and after != urls
    rig.board.release(*rig.at(720, 260), 0)
    assert len(rig.board.marks.rows[0]["tiles"]) == 1


def test_a_moved_mark_slides_instead_of_being_painted_again(rig):
    rig.key(K.Key_R)
    rig.drag((100, 100), (300, 200))
    rig.key(K.Key_V)
    rig.board.press(*rig.at(100, 150), LEFT, 0)
    url = rig.board.marks.rows[0]["tiles"][0]["url"]
    rig.board.move(*rig.at(130, 170), 0)
    row = rig.board.marks.rows[0]
    assert (row["dx"], row["dy"]) == (30, 20) and row["tiles"][0]["url"] == url
    rig.board.release(*rig.at(130, 170), 0)
    assert rig.board.marks.rows[0]["dx"] == 0 and rig.board.marks.rows[0]["tiles"][0]["url"] != url


def test_the_file_is_the_picture_with_each_mark_on_a_clean_path(rig):
    """A numbered badge leaves a current point behind; the halo of a text after it must not start there."""
    rig.board.doc.add(Text(x=300, y=200, text="Hi", size=60, w=80, h=70))
    alone = rig.board.renderer.export_png(rig.board.items())
    rig.board.doc.items.clear()
    rig.key(K.Key_N)
    rig.drag((60, 60))
    rig.board.doc.add(Text(x=300, y=200, text="Hi", size=60, w=80, h=70))
    both = rig.board.renderer.export_png(rig.board.items())
    pictures = [QtGui.QImage.fromData(data) for data in (alone, both)]
    assert all(pictures[0].copy(250, 180, 200, 120) == pictures[1].copy(250, 180, 200, 120) for _ in (0,))
    assert pictures[1].pixel(150, 100) == pictures[0].pixel(150, 100)


def test_close_lets_go(rig):
    rig.key(K.Key_B)
    rig.drag((10, 10), (300, 200))
    rig.board.close()
    assert rig.board.renderer is None and rig.board.marks.rows == [] and not rig.board.openPicture
    assert not [k for k in rig.board.provider.kept if k.startswith(("board/", "mark/", "rough/"))]
    assert not rig.board.key(0, K.Key_Return, "", 0, True, False)
