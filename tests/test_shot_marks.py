"""Curved arrows and rings as things you can click, move, crop, undo and keep."""

import json
import math

import pytest

from magpie.shot import prefs
from magpie.shot.model import Arrow, Doc, Ellipse
from magpie.shot.shapes import STYLES


def bow(style="swoosh"):
    arrow = Arrow(style=style)
    arrow.follow([(100 + 10 * i, 300 - 0.25 * i * (40 - i)) for i in range(41)])
    return arrow


@pytest.mark.parametrize("style", STYLES)
def test_click_the_bow_not_the_line_between_its_ends(style):
    arrow = bow(style)
    assert arrow.hit(*arrow.curve.at(0.6), tol=2)
    assert not arrow.hit(300, 300, tol=6)           # on the chord, 100 px below the bow
    x, y, w, h = arrow.bounds()
    assert x <= 100 and x + w >= 500 and y <= 200 <= y + h


def test_ends_stay_where_they_were_drawn():
    arrow = bow()
    assert arrow.p0 == (100, 300) and arrow.p1 == (500, 300)


def test_shift_is_a_straight_arrow_at_45_degrees():
    arrow = Arrow()
    arrow.follow([(0, 0), (60, 90), (100, 92)], straight=True)
    angle = math.degrees(math.atan2(arrow.p1[1], arrow.p1[0]))
    assert angle == pytest.approx(45)
    assert arrow.curve.at(0.5) == pytest.approx((arrow.p1[0] / 2, arrow.p1[1] / 2))


def test_moving_and_scaling_keep_the_bend():
    arrow, same = bow(), bow()
    arrow.translate(30, -20)
    assert arrow.curve.at(0.3) == pytest.approx(tuple(a + b for a, b in zip(same.curve.at(0.3), (30, -20))))
    arrow.translate(-30, 20)
    arrow.scaled(4)
    assert arrow.curve.at(0.3) == pytest.approx(tuple(4 * v for v in same.curve.at(0.3)))
    assert arrow.shape().width == pytest.approx(4 * same.shape().width, rel=0.01)     # keeps its look


def test_dragging_the_middle_bends_and_dragging_an_end_carries_the_bend():
    arrow = bow()
    arrow.drag_handle("mid", 300, 100)
    assert arrow.curve.at(0.5) == pytest.approx((300, 100))
    deep = 200 / 400
    arrow.drag_handle("p1", 900, 300)
    assert (300 - arrow.curve.at(0.5)[1]) / 800 == pytest.approx(deep)


def test_undo_gives_the_old_bend_back():
    doc = Doc(800, 600)
    doc.add(bow())
    before = doc.items[0].curve
    doc.checkpoint()
    doc.items[0].drag_handle("mid", 10, 10)
    doc.undo()
    assert doc.items[0].curve == before


def test_a_copy_is_its_own():
    arrow = bow()
    twin = arrow.copy()
    twin.translate(5, 5)
    assert arrow.p0 == (100, 300) and twin.style == arrow.style and twin.look() != arrow.look()


@pytest.mark.parametrize("style", STYLES)
def test_a_ring_is_hit_on_its_line_only_unless_filled(style):
    ring = Ellipse(p0=(100, 100), p1=(500, 400), style=style)
    assert ring.hit(100, 250, 3) and ring.hit(300, 400, 3)
    assert not ring.hit(300, 250, 3)
    ring.fill = True
    assert ring.hit(300, 250, 3)


def test_styles_are_remembered_next_to_the_emoji_platform(tmp_path):
    prefs.put(tmp_path, platform="google")
    prefs.put(tmp_path, arrow="puffy")
    prefs.put(tmp_path, circle="marker")
    prefs.put(tmp_path, platform="apple")
    assert prefs.get("arrow", STYLES, "swoosh", tmp_path) == "puffy"
    assert prefs.get("circle", STYLES, "swoosh", tmp_path) == "marker"
    assert prefs.get("platform", ("apple", "google"), "google", tmp_path) == "apple"
    assert len(list(tmp_path.rglob("*.json"))) == 1


def test_a_broken_memory_means_the_defaults(tmp_path):
    prefs.put(tmp_path, arrow="puffy")
    path = next(tmp_path.rglob("*.json"))
    path.write_text("{ not json")
    assert prefs.get("arrow", STYLES, "swoosh", tmp_path) == "swoosh"
    path.write_text(json.dumps({"arrow": "comic sans"}))
    assert prefs.get("arrow", STYLES, "swoosh", tmp_path) == "swoosh"
