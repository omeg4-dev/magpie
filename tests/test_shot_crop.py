import io

import pytest
from PIL import Image

from magpie.shot.crop import HANDLES, MIN_SIZE, CropBox
from magpie.shot.model import Doc, Rect, Redact
from magpie.shot.render import Renderer, from_pil


def picture(w=100, h=60):
    img = Image.new("RGB", (w, h))
    img.putdata([(x * 2 % 256, y * 4 % 256, (x + y) % 256) for y in range(h) for x in range(w)])
    return img


# -- CropBox ----------------------------------------------------------------

def test_starts_as_the_whole_picture():
    assert CropBox(100, 60).box() == (0, 0, 100, 60)


def test_draw_clamps_to_the_picture():
    box = CropBox(100, 60)
    box.draw_to((-20, -5), 250, 90)
    assert box.box() == (0, 0, 100, 60)


def test_draw_backwards_is_normalised():
    box = CropBox(100, 60)
    box.draw_to((80, 50), 20, 10)
    assert box.box() == (20, 10, 60, 40)


def test_draw_keep_ratio_is_square_and_inside():
    box = CropBox(100, 60)
    box.draw_to((10, 10), 90, 20, keep_ratio=True)
    x, y, w, h = box.box()
    assert w == h and x + w <= 100 and y + h <= 60
    box.draw_to((50, 30), 200, 200, keep_ratio=True)     # room is 30 down, 50 right
    _, _, w, h = box.box()
    assert w == h == 30


def test_move_stops_at_the_edge_without_squashing():
    box = CropBox(100, 60, 10, 10, 50, 40)
    box.move(500, 500)
    assert box.box() == (60, 30, 40, 30)
    box.move(-500, -500)
    assert box.box() == (0, 0, 40, 30)


@pytest.mark.parametrize("name,point,expected", [
    ("nw", (5, 5), (5, 5, 45, 35)),
    ("n", (99, 5), (10, 5, 40, 35)),         # n moves only y
    ("ne", (70, 5), (10, 5, 60, 35)),
    ("e", (70, 99), (10, 10, 60, 30)),       # e moves only x
    ("se", (70, 50), (10, 10, 60, 40)),
    ("s", (0, 50), (10, 10, 40, 40)),
    ("sw", (5, 50), (5, 10, 45, 40)),
    ("w", (5, 0), (5, 10, 45, 30)),
])
def test_each_handle_moves_only_its_side(name, point, expected):
    box = CropBox(100, 60, 10, 10, 50, 40)
    box.drag_handle(name, *point)
    assert box.box() == expected


def test_handle_cannot_cross_the_opposite_side_or_go_below_minimum():
    box = CropBox(100, 60, 10, 10, 50, 40)
    box.drag_handle("e", 0, 0)
    x, _, w, _ = box.box()
    assert x == 10 and w == MIN_SIZE
    box.drag_handle("n", 0, 500)
    _, _, _, h = box.box()
    assert h == MIN_SIZE


def test_corner_keep_ratio_makes_a_square():
    box = CropBox(100, 60, 10, 10, 50, 40)
    box.drag_handle("se", 90, 30, keep_ratio=True)
    _, _, w, h = box.box()
    assert w == h


def test_handles_are_the_eight_and_on_the_edges():
    box = CropBox(100, 60, 10, 10, 50, 40)
    handles = box.handles()
    assert set(handles) == set(HANDLES)
    assert handles["nw"] == (10, 10) and handles["se"] == (50, 40)
    assert handles["n"] == (30, 10) and handles["w"] == (10, 25)


def test_big_enough_and_contains():
    box = CropBox(100, 60, 10, 10, 12, 12)
    assert not box.big_enough
    box = CropBox(100, 60, 10, 10, 50, 40)
    assert box.big_enough and box.contains(30, 25) and not box.contains(60, 25)


# -- Doc.crop ---------------------------------------------------------------

def test_crop_moves_items_and_drops_those_outside():
    doc = Doc(100, 60)
    inside = doc.add(Rect(p0=(30, 20), p1=(50, 30)))
    outside = doc.add(Rect(p0=(2, 2), p1=(8, 8)))
    straddle = doc.add(Rect(p0=(15, 15), p1=(40, 25)))
    doc.crop(20, 10, 40, 30, "new")
    assert (doc.width, doc.height, doc.base) == (40, 30, "new")
    assert doc.get(outside.id) is None
    assert inside.p0 == (10, 10) and inside.p1 == (30, 20)
    assert doc.get(straddle.id) is straddle and straddle.p0 == (-5, 5)


def test_undo_and_redo_bring_back_size_base_and_items():
    doc = Doc(100, 60)
    doc.base = "old"
    kept = doc.add(Rect(p0=(30, 20), p1=(50, 30)))
    gone = doc.add(Rect(p0=(2, 2), p1=(8, 8)))
    doc.crop(20, 10, 40, 30, "new")
    assert doc.undo()
    assert (doc.width, doc.height, doc.base) == (100, 60, "old")
    assert {i.id for i in doc} == {kept.id, gone.id}
    assert doc.get(kept.id).p0 == (30, 20)
    assert doc.redo()
    assert (doc.width, doc.height, doc.base) == (40, 30, "new")
    assert [i.id for i in doc] == [kept.id]
    assert doc.get(kept.id).p0 == (10, 10)


def test_crop_then_annotation_then_undo_steps_back_one_at_a_time():
    doc = Doc(100, 60)
    doc.base = "old"
    doc.crop(0, 0, 50, 30, "new")
    doc.checkpoint()
    doc.add(Rect(p0=(1, 1), p1=(9, 9)))
    doc.undo()
    assert doc.width == 50 and doc.base == "new" and len(doc) == 0
    doc.undo()
    assert doc.width == 100 and doc.base == "old"


# -- Renderer.cropped -------------------------------------------------------

def test_cropped_renderer_has_the_window_pixels():
    src = picture()
    renderer = Renderer(from_pil(src)).cropped(20, 10, 40, 30)
    assert (renderer.width, renderer.height) == (40, 30)
    out = Image.open(io.BytesIO(renderer.export_png([]))).convert("RGB")
    assert out.size == (40, 30)
    assert out.getpixel((0, 0)) == src.getpixel((20, 10))
    assert out.getpixel((39, 29)) == src.getpixel((59, 39))


def test_export_after_crop_draws_the_annotation_at_the_shifted_spot():
    renderer = Renderer(from_pil(picture()))
    doc = Doc(100, 60)
    bar = doc.add(Redact(p0=(30, 20), p1=(50, 30), color=(1.0, 0.0, 0.0, 1.0)))
    cropped = renderer.cropped(20, 10, 40, 30)
    doc.crop(20, 10, 40, 30, cropped)
    out = Image.open(io.BytesIO(cropped.export_png(doc.items))).convert("RGB")
    assert out.size == (40, 30)
    assert out.getpixel((15, 15)) == (255, 0, 0)            # inside the shifted bar
    assert out.getpixel((2, 2)) != (255, 0, 0)
    assert bar.p0 == (10, 10)
