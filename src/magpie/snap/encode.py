"""A screenshot as a PNG, on all processors at once.

Cairo's writer takes 130 ms for a monitor on one of them, and saving should be one small movement. Here the rows are
filtered with numpy and cut into pieces that are deflated side by side: every piece gets the 32 KB before it as its
dictionary and ends on a byte boundary, so that the pieces joined together are one ordinary deflate stream. numpy and
zlib both let go of Python's lock while they work.
"""

from __future__ import annotations

import io
import os
import struct
import sys
import time
import zlib
from concurrent.futures import ThreadPoolExecutor

import cairo
import numpy as np

__all__ = ["png", "adler32_combine"]

LEVEL = 6
WINDOW = 32768
THREADS = min(16, os.cpu_count() or 4)
PIECE = 1 << 17                                      # a piece of fewer bytes than this is not worth a thread of its own
BASE = 65521                                         # of Adler-32


def _warm() -> ThreadPoolExecutor:
    """The threads are there before the first picture, not made while somebody waits for it."""
    pool = ThreadPoolExecutor(THREADS, thread_name_prefix="png")
    list(pool.map(time.sleep, [0.002] * THREADS))
    return pool


POOL = _warm()


def adler32_combine(first: int, second: int, length: int) -> int:
    """The Adler-32 of two runs of bytes, from the two sums and the length of the second run."""
    rest = length % BASE
    low = first & 0xffff
    high = (rest * low + (first >> 16) + (second >> 16) - rest) % BASE
    low = (low + (second & 0xffff) - 1) % BASE
    return high << 16 | low


def _filter(pixels: np.ndarray, top: int, bottom: int) -> np.ndarray:
    """Rows `top` to `bottom` as PNG wants them: a filter's number and the filtered RGB. Each row takes None, Sub or Up,
    whichever leaves the smallest numbers: as small as trying all five on screens, in a third of the time."""
    rows, width = bottom - top, pixels.shape[1] * 3
    above = max(0, top - 1)
    rgb = pixels[above:bottom, :, 2::-1].reshape(bottom - above, width)     # cairo's bytes are B, G, R, A
    plain = rgb[top - above:]
    up = np.zeros_like(plain)
    up[0 if top else 1:] = rgb[:rows if top else rows - 1]
    sub = plain.copy()
    sub[:, 3:] -= plain[:, :-3]
    candidates = (plain, sub, plain - up)
    sums = np.stack([np.minimum(c, 0 - c).sum(axis=1, dtype=np.uint32) for c in candidates])
    best = sums.argmin(axis=0)
    out = np.empty((rows, width + 1), np.uint8)
    out[:, 0] = best
    for kind, filtered in enumerate(candidates):
        chosen = best == kind
        out[chosen, 1:] = filtered[chosen]
    return out


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(data, zlib.crc32(kind)))


def _parallel(surface: cairo.ImageSurface) -> bytes:
    surface.flush()
    width, height, stride = surface.get_width(), surface.get_height(), surface.get_stride()
    pixels = np.frombuffer(surface.get_data(), np.uint8, stride * height).reshape(height, stride)[:, :width * 4].reshape(height, width, 4)
    count = max(1, min(height, 2 * THREADS, height * (width * 3 + 1) // PIECE))
    cuts = [height * n // count for n in range(count + 1)]
    each = map if count == 1 else POOL.map
    rows = list(each(_filter, [pixels] * count, cuts[:-1], cuts[1:]))

    def deflate(n: int) -> tuple[bytes, int]:
        known = {"zdict": rows[n - 1].ravel()[-WINDOW:].tobytes()} if n else {}
        squeeze = zlib.compressobj(LEVEL, zlib.DEFLATED, -15, 9, **known)
        data = squeeze.compress(rows[n]) + squeeze.flush(zlib.Z_FINISH if n == count - 1 else zlib.Z_SYNC_FLUSH)
        return data, zlib.adler32(rows[n])

    parts = list(each(deflate, range(count)))
    check = 1
    for (_data, own), piece in zip(parts, rows):
        check = adler32_combine(check, own, piece.size)
    stream = b"".join([b"\x78\x9c", *(data for data, _own in parts), struct.pack(">I", check)])
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"".join([b"\x89PNG\r\n\x1a\n", _chunk(b"IHDR", header), _chunk(b"IDAT", stream), _chunk(b"IEND", b"")])


def png(surface: cairo.ImageSurface) -> bytes:
    """`surface` is an opaque ARGB32 picture. Whatever goes wrong, cairo's own writer still gives one."""
    try:
        if surface.get_format() not in (cairo.FORMAT_ARGB32, cairo.FORMAT_RGB24):
            raise ValueError("not 32 bits a pixel")
        return _parallel(surface)
    except Exception as error:                       # noqa: BLE001 - a screenshot that is slow is better than none
        print(f"magpie shot: writing the PNG the slow way ({error})", file=sys.stderr)
        out = io.BytesIO()
        surface.write_to_png(out)
        return out.getvalue()
