"""Where the picture lies: home, zoom there and back, how far it can be pushed, and a picture too large for the monitor."""
import pytest

from magpie.snap.place import MARGIN, Place, between, fitted

ROOM = (2560, 1440)


def cut_out():
    return Place(800, 500, ROOM, (400, 300))


def test_home_is_where_it_was_cut_one_pixel_on_one():
    p = cut_out()
    assert (p.ox, p.oy, p.scale) == (400, 300, 1.0) and p.at_home and p.percent == 100


def test_zoom_at_a_point_keeps_the_point_and_comes_back_exactly_home():
    p = cut_out()
    at = p.to_image(523, 411)
    p.zoom_at(523, 411, 1.15)
    assert not p.at_home and p.to_screen(*at) == pytest.approx((523, 411))
    p.zoom_at(523, 411, 1.15)
    p.zoom_at(1900, 90, 1 / 1.15)
    p.zoom_at(10, 10, 1 / 1.15)
    assert (p.ox, p.oy, p.scale) == (400, 300, 1.0) and p.at_home


def test_reset_goes_home():
    p = cut_out()
    p.zoom_at(700, 500, 3)
    p.pan(100, 50)
    p.reset()
    assert p.at_home


@pytest.mark.parametrize("push, stands", [((-10_000, -10_000), (0, 0)), ((10_000, 10_000), (2560 - 800, 1440 - 500))])
def test_a_small_picture_stays_on_the_monitor(push, stands):
    p = cut_out()
    p.pan(*push)
    assert (p.ox, p.oy) == stands


def test_a_picture_larger_than_the_monitor_covers_it():
    p = cut_out()
    p.zoom_at(1280, 720, 8)
    p.pan(100_000, 100_000)
    assert (p.ox, p.oy) == (0, 0)
    p.pan(-100_000, -100_000)
    assert (p.ox, p.oy) == (2560 - 800 * 8, 1440 - 500 * 8)


def test_zoom_limits():
    p = cut_out()
    for _ in range(80):
        p.zoom_at(400, 300, 1.15)
    assert p.scale == 32
    for _ in range(80):
        p.zoom_at(400, 300, 1 / 1.15)
    assert p.scale == p.min_scale == 1.0                      # a small picture does not get smaller than it is, as before


def test_fitted_is_whole_centred_with_a_margin_and_room_below():
    x, y, scale = fitted(5120, 1440, ROOM, 175)
    w, h = 5120 * scale, 1440 * scale
    assert x == pytest.approx((ROOM[0] - w) / 2, abs=1) and x >= ROOM[0] * MARGIN - 1
    assert y >= ROOM[1] * MARGIN - 1 and ROOM[1] - (y + h) >= ROOM[1] * MARGIN + 175 - 1
    p = Place(5120, 1440, ROOM, (x, y), scale)
    assert p.at_home and p.min_scale <= scale
    p.zoom_at(1000, 500, 1.15)
    p.zoom_at(1000, 500, 1 / 1.15)
    assert p.at_home


def test_fitted_never_magnifies():
    assert fitted(300, 200, ROOM, 175)[2] == 1.0


def test_between():
    assert between((0, 10, 1), (10, 20, 2), 0.5) == (5, 15, 1.5)
