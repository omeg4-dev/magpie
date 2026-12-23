"""What the canvas shows has to be what the file gets, part for part."""

import cairo
import pytest

from magpie.shot.canvas import CELL, occupied
from magpie.shot.model import Arrow, Ellipse
from magpie.shot.render import paint_mark, painted
from magpie.shot.shapes import STYLES


def marks():
    for style in STYLES:
        for size in (0.65, 1.0, 1.9):
            bow = Arrow(p0=(150, 900), p1=(1400, 700), style=style, size=size)
            bow.follow([(150 + 1250 * i / 40, 900 - 0.4 * i * (40 - i) * 2.2 - 5 * i) for i in range(41)])
            yield bow
            yield Arrow(p0=(1500, 150), p1=(200, 1000), style=style, size=size)
            yield Ellipse(p0=(120, 120), p1=(1500, 1000), style=style, size=size)
            yield Ellipse(p0=(120, 120), p1=(1500, 1000), style=style, size=size, fill=True)


@pytest.mark.parametrize("k", [1.0, 0.61, 1.7])
def test_no_paint_is_lost(k):
    for mark in marks():
        x, y, w, h = painted(mark)
        x0, y0, w, h = int(x * k) - 1, int(y * k) - 1, int(w * k) + 3, int(h * k) + 3
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(surface)
        ctx.save()
        ctx.translate(-x0, -y0)
        ctx.scale(k, k)
        paint_mark(ctx, mark)
        ctx.restore()
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        for run in occupied(mark, k, x0, y0, w, h):
            ctx.rectangle(*run)
        ctx.fill()
        surface.flush()
        assert not bytes(surface.get_data()).strip(b"\0"), (mark.kind, mark.style, mark.size)


def test_an_empty_middle_costs_nothing():
    ring = Ellipse(p0=(0, 0), p1=(1600, 1200))
    x, y, w, h = painted(ring)
    runs = occupied(ring, 1.0, int(x), int(y), int(w), int(h))
    assert sum(a * b for _x, _y, a, b in runs) < 0.65 * w * h
    assert all(a % CELL == 0 and b % CELL == 0 for a, b, _w, _h in runs)


def test_no_paint_outside_the_box():
    """The canvas makes its surfaces as big as painted() says."""
    for mark in marks():
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1900, 1400)
        ctx = cairo.Context(surface)
        ctx.translate(150, 150)
        paint_mark(ctx, mark)
        ctx.set_operator(cairo.OPERATOR_CLEAR)
        ctx.rectangle(*painted(mark))
        ctx.fill()
        surface.flush()
        assert not bytes(surface.get_data()).strip(b"\0"), (mark.kind, mark.style, mark.size)
