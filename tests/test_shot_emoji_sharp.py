"""Big emoji stickers: AI upscale of the font bitmap, its cache, and the swap."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from PIL import Image

from magpie.shot import emoji, upscale
from magpie.shot.model import Doc, Sticker

GOOGLE = next(p for p in emoji.PLATFORMS if p.id == "google")
needs_font = pytest.mark.skipif(not GOOGLE.path.exists(), reason="Noto Color Emoji missing")


def _gpu_runs() -> bool:
    """The raw binary upscales a blank tile (fails when e.g. a game holds the VRAM)."""
    import subprocess
    import tempfile

    if not upscale.available():
        return False
    with tempfile.TemporaryDirectory() as tmp:
        Image.new("RGB", (8, 8)).save(f"{tmp}/a.png")
        run = subprocess.run([upscale.binary(), "-i", f"{tmp}/a.png", "-o", f"{tmp}/b.png",
                              "-n", upscale.ANIME_MODEL, "-s", "4", "-g", "0"],
                             capture_output=True, timeout=60)
        return run.returncode == 0


needs_gpu = pytest.mark.skipif(not _gpu_runs(), reason="realesrgan-ncnn-vulkan missing or GPU busy")


def _ring() -> Image.Image:
    """A red dot on transparent black, the way font bitmaps store it."""
    im = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for x in range(6, 10):
        for y in range(6, 10):
            im.putpixel((x, y), (255, 0, 0, 255))
    return im


def test_bleed_fills_transparent_pixels_with_neighbour_colour():
    rgb = upscale.bleed(_ring())
    assert rgb.mode == "RGB" and rgb.size == (16, 16)
    assert rgb.getpixel((7, 7)) == (255, 0, 0)  # visible pixels keep their colour
    r, g, b = rgb.getpixel((0, 0))  # far corner: was black, now red
    assert r > 200 and g < 30 and b < 30


def test_sharp_path_names_by_codepoints(tmp_path):
    assert emoji.sharp_path(GOOGLE, "👍🏽", tmp_path) == tmp_path / "google" / "1f44d-1f3fd.png"


@needs_font
def test_sharpen_without_upscaler_gives_none_and_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(upscale, "available", lambda: False)
    assert emoji.sharpen(GOOGLE, "😀", tmp_path) is None
    assert not any(tmp_path.rglob("*.png"))


@needs_font
def test_sharpen_stores_result_and_reuses_it(tmp_path, monkeypatch):
    calls = []

    def fake(image, **_kw):
        calls.append(image.size)
        return image.resize((image.width * 4, image.height * 4))

    monkeypatch.setattr(upscale, "available", lambda: True)
    monkeypatch.setattr(upscale, "sharpen", fake)
    first = emoji.sharpen(GOOGLE, "😀", tmp_path)
    native = emoji.native(GOOGLE, "😀")
    assert first.size == (native.width * 4, native.height * 4)
    assert emoji.sharp_path(GOOGLE, "😀", tmp_path).exists()
    assert emoji.cached_sharp(GOOGLE, "😀", tmp_path).size == first.size
    emoji.sharpen(GOOGLE, "😀", tmp_path)
    assert len(calls) == 1  # second call came from disk


@needs_font
def test_sticker_uses_given_source():
    src = Image.new("RGBA", (40, 20), (0, 255, 0, 255))
    out = emoji.sticker(GOOGLE, "😀", 100, source=src)
    assert out.size == (100, 100)
    assert out.getpixel((50, 50)) == (0, 255, 0, 255)
    assert out.getpixel((50, 5))[3] == 0  # letterboxed, not stretched


def _soft_edge_share(alpha: Image.Image) -> float:
    """Share of the visible area that is half-transparent: the blurrier the
    outline, the wider that band."""
    hist = alpha.histogram()
    soft = sum(hist[16:240])
    return soft / max(1, sum(hist[16:]))


@needs_font
@needs_gpu
def test_real_upscale_is_4x_and_crisper_than_lanczos(tmp_path):
    native = emoji.native(GOOGLE, "😀")
    t = time.monotonic()
    sharp = emoji.sharpen(GOOGLE, "😀", tmp_path)
    took = time.monotonic() - t
    assert sharp is not None, "upscaler ran but returned nothing"
    assert sharp.size == (native.width * 4, native.height * 4)
    lanczos = native.resize(sharp.size, Image.LANCZOS)
    soft_ai = _soft_edge_share(sharp.getchannel("A"))
    soft_lz = _soft_edge_share(lanczos.getchannel("A"))
    print(f"\nupscale {took:.2f}s  soft edge: ai {soft_ai:.4f}  lanczos {soft_lz:.4f}")
    assert soft_ai < soft_lz * 0.6


@needs_gpu
def test_real_upscale_leaves_no_dark_fringe():
    from PIL import ImageDraw

    big = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    ImageDraw.Draw(big).ellipse((40, 40, 360, 360), fill=(255, 220, 0, 255))
    disc = big.resize((100, 100), Image.LANCZOS)
    sharp = upscale.sharpen(disc)
    rgb, a = sharp.convert("RGB"), sharp.getchannel("A")
    edge = [rgb.getpixel((x, y)) for x in range(sharp.width) for y in range(sharp.height)
            if 32 < a.getpixel((x, y)) < 224]
    assert edge
    mean = [sum(p[i] for p in edge) / len(edge) for i in range(3)]
    assert mean[0] > 230 and mean[1] > 190, f"yellow outline went dark: {mean}"


def test_every_item_includes_undo_and_redo_copies():
    doc = Doc(100, 100)
    doc.checkpoint()
    doc.add(Sticker(char="😀", platform="google"))
    doc.checkpoint()
    doc.add(Sticker(char="🔥", platform="google"))
    doc.undo()
    chars = [i.char for i in doc.every_item() if isinstance(i, Sticker)]
    assert chars.count("😀") >= 2 and "🔥" in chars  # live, undo copy, redo copy


def test_editor_swaps_sharp_surface_into_matching_stickers():
    from magpie.shot.editor import Editor

    doc = Doc(100, 100)
    doc.checkpoint()
    hit = Sticker(char="😀", platform="google", surface="soft")
    other = Sticker(char="😀", platform="apple", surface="soft")
    doc.add(hit)
    doc.add(other)
    doc.checkpoint()  # an undo copy that must also get the sharp pixels
    drawn = []
    fake = SimpleNamespace(doc=doc, _changed=lambda: drawn.append(1))
    Editor._sticker_sharpened(fake, None, "sharp", "😀", "google")
    google = [i for i in doc.every_item() if isinstance(i, Sticker) and i.platform == "google"]
    assert len(google) >= 2 and all(i.surface == "sharp" for i in google)
    assert other.surface == "soft"
    assert drawn


@needs_font
def test_picker_places_soft_then_emits_sharpened(tmp_path, monkeypatch):
    from gi.repository import GLib

    from magpie.shot import emojipicker

    monkeypatch.setattr(emoji, "SHARP_DIR", tmp_path / "cache")
    monkeypatch.setattr(emoji, "upscale_available", lambda: True)
    monkeypatch.setattr(emojipicker, "STATE", tmp_path / "state")
    monkeypatch.setattr(emoji, "sharpen",
                        lambda p, c, root=None: Image.new("RGBA", (400, 384), (9, 9, 9, 255)))
    picker = emojipicker.EmojiPicker(tmp_path / "recents.json")
    picker.platform = GOOGLE
    events = []
    picker.connect("picked", lambda _p, s, c, pid: events.append(("picked", s.get_width(), c, pid)))
    picker.connect("sharpened", lambda _p, s, c, pid: events.append(("sharpened", s.get_width(), c, pid)))
    picker._choose("😀")
    ctx = GLib.MainContext.default()
    deadline = time.monotonic() + 5
    while len(events) < 2 and time.monotonic() < deadline:
        ctx.iteration(False)
        time.sleep(0.01)
    assert events == [("picked", emojipicker.PLACED, "😀", "google"),
                      ("sharpened", 400, "😀", "google")]


def test_failed_upscale_still_releases_and_keeps_soft_surface():
    from magpie.shot.editor import Editor

    doc = Doc(100, 100)
    item = Sticker(char="😀", platform="google", surface="soft")
    doc.add(item)
    drawn = []
    fake = SimpleNamespace(doc=doc, _changed=lambda: drawn.append(1))
    Editor._sticker_sharpened(fake, None, None, "😀", "google")
    assert item.surface == "soft" and drawn


def _editor_stub(pending: set, saved: list):
    from magpie.shot.editor import Editor

    doc = Doc(100, 100)
    doc.add(Sticker(char="😀", platform="google", surface="soft"))
    stub = SimpleNamespace(
        doc=doc, renderer=object(), picker=SimpleNamespace(
            is_sharpening=lambda pid, ch: (pid, ch) in pending),
        _finish_text=lambda: None, _close=lambda: None,
        _on_save=lambda r, items: saved.append(items))
    stub._sharpening = lambda: Editor._sharpening(stub)
    return Editor, stub


def test_save_is_held_while_a_sticker_is_sharpening():
    pending, saved = {("google", "😀")}, []
    Editor, stub = _editor_stub(pending, saved)
    Editor.save(stub)
    assert saved == []  # Enter did nothing
    pending.clear()
    Editor.save(stub)
    assert len(saved) == 1


def test_deleted_sticker_does_not_hold_save():
    pending, saved = {("google", "🔥")}, []  # sharpening something not on the page
    Editor, stub = _editor_stub(pending, saved)
    Editor.save(stub)
    assert len(saved) == 1


def _edge_vs_inside_luma(image: Image.Image) -> tuple[float, float]:
    lum = lambda p: 0.3 * p[0] + 0.59 * p[1] + 0.11 * p[2]  # noqa: E731
    px = list(image.convert("RGBA").get_flattened_data())
    edge = sorted(lum(p) for p in px if 64 <= p[3] < 192)
    inside = sorted(lum(p) for p in px if p[3] == 255)
    return edge[len(edge) // 2], inside[len(inside) // 2]


@needs_font
def test_native_edges_are_not_darkened():
    """Pillow draws the bitmap over transparent black, which leaves premultiplied
    (dark) colour in the half-transparent edge; the upscaler turns that into a
    dark outline. native() must hand out straight colour."""
    edge, inside = _edge_vs_inside_luma(emoji.native(GOOGLE, "😀"))
    assert edge > inside * 0.75, (edge, inside)
