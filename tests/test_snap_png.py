"""The PNG writer's files: valid, pixel for pixel the source, and as small and quick as they have to be."""
import io
import shutil
import struct
import subprocess
import time
import zlib

import cairo
import numpy as np
import pytest
from PIL import Image

from magpie.snap import encode


def surface(rgb: np.ndarray) -> cairo.ImageSurface:
    h, w = rgb.shape[:2]
    made = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    data = np.frombuffer(made.get_data(), np.uint8).reshape(h, made.get_stride())
    data[:, :w * 4:4], data[:, 1:w * 4:4], data[:, 2:w * 4:4], data[:, 3:w * 4:4] = rgb[..., 2], rgb[..., 1], rgb[..., 0], 255
    made.mark_dirty()
    return made


def picture(kind: str, w: int, h: int, seed: int = 1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    if kind == "noise":
        return rng.integers(0, 256, (h, w, 3), np.uint8)
    out = np.full((h, w, 3), (30, 32, 44), np.uint8)
    if kind == "text":                               # lines of little glyph-like blocks on a flat ground
        glyphs = (rng.random((16, 64, 8)) > 0.6).astype(np.uint8) * 190
        for y in range(4, h - 16, 22):
            row = np.concatenate([glyphs[:, n] for n in rng.integers(0, 64, w // 8 + 1)], axis=1)[:, :w]
            out[y:y + 16] += row[..., None]
    return out


def chunks(data: bytes):
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    at = 8
    while at < len(data):
        size = struct.unpack(">I", data[at:at + 4])[0]
        kind, body = data[at + 4:at + 8], data[at + 8:at + 8 + size]
        assert struct.unpack(">I", data[at + 8 + size:at + 12 + size])[0] == zlib.crc32(kind + body), kind
        yield kind, body
        at += 12 + size
    assert at == len(data)


def check(rgb: np.ndarray, data: bytes) -> None:
    h, w = rgb.shape[:2]
    parts = list(chunks(data))
    assert [k for k, _ in parts] == [b"IHDR", b"IDAT", b"IEND"]
    assert struct.unpack(">IIBBBBB", parts[0][1]) == (w, h, 8, 2, 0, 0, 0)
    stream = parts[1][1]
    raw = zlib.decompress(stream)                    # raises on a wrong Adler-32
    assert len(raw) == h * (w * 3 + 1)
    assert struct.unpack(">I", stream[-4:])[0] == zlib.adler32(raw)
    with Image.open(io.BytesIO(data)) as image:
        assert image.mode == "RGB" and np.array_equal(np.asarray(image), rgb)


def by_cairo(data: bytes, rgb: np.ndarray) -> None:
    back = cairo.ImageSurface.create_from_png(io.BytesIO(data))
    h, w = rgb.shape[:2]
    pixels = np.frombuffer(back.get_data(), np.uint8).reshape(h, back.get_stride())[:, :w * 4].reshape(h, w, 4)
    assert np.array_equal(pixels[..., 2::-1], rgb)


@pytest.mark.parametrize("w,h", [(1, 1), (1, 977), (977, 1), (2, 2), (3, 5), (1919, 7), (2561, 33)])
@pytest.mark.parametrize("kind", ["noise", "flat", "text"])
def test_small_and_odd(w, h, kind):
    rgb = picture(kind, w, h)
    data = encode.png(surface(rgb))
    check(rgb, data)
    by_cairo(data, rgb)


def test_rgb24_and_padded_stride():
    rgb = picture("text", 317, 193)
    h, w = rgb.shape[:2]
    stride = w * 4 + 32
    buf = bytearray(h * stride)
    view = np.frombuffer(buf, np.uint8).reshape(h, stride)
    view[:, :w * 4:4], view[:, 1:w * 4:4], view[:, 2:w * 4:4], view[:, 3:w * 4:4] = rgb[..., 2], rgb[..., 1], rgb[..., 0], 255
    padded = cairo.ImageSurface.create_for_data(buf, cairo.FORMAT_RGB24, w, h, stride)
    data = encode.png(padded)
    check(rgb, data)
    by_cairo(data, rgb)


def test_adler32_combine():
    rng = np.random.default_rng(13)
    for n in (1, 17, 65521, 131072):
        a = rng.integers(0, 256, n, np.uint8).tobytes()
        b = rng.integers(0, 256, n + 73, np.uint8).tobytes()
        assert encode.adler32_combine(zlib.adler32(a), zlib.adler32(b), len(b)) == zlib.adler32(a + b)


@pytest.mark.parametrize("w,h,kind", [(2560, 1440, "text"), (2560, 1440, "noise"), (4960, 1440, "flat"), (4960, 1440, "text")])
def test_monitor_sized(w, h, kind):
    rgb = picture(kind, w, h)
    check(rgb, encode.png(surface(rgb)))


def test_huge():
    try:
        free = int(next(line for line in open("/proc/meminfo") if line.startswith("MemAvailable")).split()[1])
    except (OSError, StopIteration):
        free = 0
    if free < 3_000_000:
        pytest.skip("memory is short")
    rgb = picture("text", 8000, 8000)
    check(rgb, encode.png(surface(rgb)))


def test_random_sizes():
    rng = np.random.default_rng(7)
    for n in range(50):
        w, h = int(rng.integers(1, 1200)), int(rng.integers(1, 300))
        rgb = picture(("noise", "flat", "text")[n % 3], w, h, n)
        check(rgb, encode.png(surface(rgb)))


@pytest.mark.parametrize("tool", ["magick", "ffmpeg", "pngcheck"])
def test_other_decoders(tool, tmp_path):
    if not shutil.which(tool):
        pytest.skip(f"no {tool}")
    rgb = picture("text", 1281, 403)
    path = tmp_path / "a.png"
    path.write_bytes(encode.png(surface(rgb)))
    command = {"magick": ["magick", str(path), "-depth", "8", "rgb:-"], "pngcheck": ["pngcheck", str(path)],
               "ffmpeg": ["ffmpeg", "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]}[tool]
    done = subprocess.run(command, capture_output=True, timeout=30, check=True)
    assert not done.stderr
    if tool != "pngcheck":
        assert done.stdout == rgb.tobytes()


def test_time_and_size_of_a_monitor():
    made = surface(picture("text", 2560, 1440))
    best, cairo_best = 9.0, 9.0
    for _ in range(3):
        begin = time.perf_counter()
        ours = encode.png(made)
        best = min(best, time.perf_counter() - begin)
        out = io.BytesIO()
        begin = time.perf_counter()
        made.write_to_png(out)
        cairo_best = min(cairo_best, time.perf_counter() - begin)
    print(f"2560x1440 text: {best * 1000:.0f} ms, {len(ours)} bytes; cairo {cairo_best * 1000:.0f} ms, {len(out.getvalue())} bytes")
    assert len(ours) <= 1.2 * len(out.getvalue())
    assert best < 0.150                              # a loaded machine: Enter to clipboard has 150 ms in all
