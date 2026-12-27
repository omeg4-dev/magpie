import io
import struct
import zlib

import cairo
import numpy as np
import pytest
from PIL import Image

from magpie.snap import encode


def surface(pixels: np.ndarray) -> cairo.ImageSurface:
    """An opaque ARGB32 surface from RGB."""
    height, width = pixels.shape[:2]
    made = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    data = np.frombuffer(made.get_data(), np.uint8).reshape(height, made.get_stride())
    bgra = np.full((height, width, 4), 255, np.uint8)
    bgra[..., :3] = pixels[..., ::-1]
    data[:, :width * 4] = bgra.reshape(height, width * 4)
    made.mark_dirty()
    return made


def noise(width, height, seed=1):
    return np.random.default_rng(seed).integers(0, 256, (height, width, 3), np.uint8)


def flat(width, height):
    return np.full((height, width, 3), (40, 90, 200), np.uint8)


def banded(width, height):
    """Rows that want different filters, so that every one of them is taken."""
    made = flat(width, height).copy()
    made[::3] = noise(width, len(range(0, height, 3)))
    made[1::7] = (np.arange(width) % 256)[None, :, None]
    return made


def chunks(data: bytes):
    at = 8
    while at < len(data):
        length, kind = struct.unpack(">I4s", data[at:at + 8])
        body = data[at + 8:at + 8 + length]
        assert struct.unpack(">I", data[at + 8 + length:at + 12 + length])[0] == zlib.crc32(kind + body)
        yield kind, body
        at += 12 + length


@pytest.mark.parametrize("make,size", [(noise, (311, 207)), (flat, (640, 480)), (noise, (1, 1)), (noise, (1, 901)), (noise, (901, 1)),
                                       (noise, (3000, 2000)), (flat, (3000, 2000)), (banded, (1700, 1100))])
def test_every_decoder_reads_it_and_the_pixels_are_the_same(make, size):
    pixels = make(*size)
    made = encode.png(surface(pixels))
    assert made.startswith(b"\x89PNG\r\n\x1a\n")
    assert [kind for kind, _ in chunks(made)] == [b"IHDR", b"IDAT", b"IEND"]
    assert np.array_equal(np.array(Image.open(io.BytesIO(made))), pixels)
    again = cairo.ImageSurface.create_from_png(io.BytesIO(made))
    seen = np.frombuffer(again.get_data(), np.uint8).reshape(again.get_height(), again.get_stride())[:, :size[0] * 4].reshape(size[1], size[0], 4)
    assert np.array_equal(seen[..., 2::-1], pixels)


def test_the_stream_is_one_and_its_adler_is_right():
    pixels = banded(2000, 700)
    idat = dict(chunks(encode.png(surface(pixels))))[b"IDAT"]
    whole = zlib.decompressobj()
    rows = whole.decompress(idat)
    assert whole.eof and not whole.unused_data           # zlib checks the Adler-32 itself
    assert len(rows) == 700 * (2000 * 3 + 1)
    assert struct.unpack(">I", idat[-4:])[0] == zlib.adler32(rows)
    assert set(np.frombuffer(rows, np.uint8)[::2000 * 3 + 1]) == {0, 1, 2}


@pytest.mark.parametrize("cut", [0, 1, 65520, 65521, 65522, 200_000])
def test_adler_of_two_halves(cut):
    data = noise(300, 300).tobytes()
    assert encode.adler32_combine(zlib.adler32(data[:-cut or None]), zlib.adler32(data[len(data) - cut:]), cut) == zlib.adler32(data)


def test_as_small_as_cairo_on_a_screen():
    pixels = np.full((600, 900, 3), 245, np.uint8)
    for y in range(20, 580, 23):
        pixels[y:y + 9, 40:860:3] = noise(274, 1, y)[0]
    made = surface(pixels)
    theirs = io.BytesIO()
    made.write_to_png(theirs)
    assert len(encode.png(made)) <= 1.2 * len(theirs.getvalue())


def test_a_failure_falls_back_to_cairo(monkeypatch, capsys):
    monkeypatch.setattr(encode, "_parallel", lambda s: (_ for _ in ()).throw(MemoryError("full")))
    pixels = noise(40, 30)
    assert np.array_equal(np.array(Image.open(io.BytesIO(encode.png(surface(pixels)))).convert("RGB")), pixels)
    assert "slow way" in capsys.readouterr().err


def test_the_threads_are_there_already():
    assert len(encode.POOL._threads) == encode.THREADS
