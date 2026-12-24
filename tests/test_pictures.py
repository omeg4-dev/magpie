"""What the window refuses to draw."""

import tracemalloc

import pytest

pytest.importorskip("PySide6")

from PIL import Image  # noqa: E402

from magpie.window import pictures  # noqa: E402


@pytest.mark.filterwarnings("ignore::PIL.Image.DecompressionBombWarning")
@pytest.mark.parametrize("size", [(12_000, 9_000), (20_000, 12_000)])                   # above our limit, and above Pillow's own
def test_a_small_file_that_unpacks_to_gigabytes_is_not_unpacked(tmp_path, size, monkeypatch):
    path = tmp_path / "bomb.png"
    Image.new("1", size).save(path)
    assert path.stat().st_size < 100_000
    monkeypatch.setattr(Image.Image, "load", lambda self: pytest.fail("unpacked"))
    tracemalloc.start()
    with pytest.raises((OSError, Image.DecompressionBombError)):
        pictures._open(path, "image/png", (100, 100))
    assert tracemalloc.get_traced_memory()[1] < 5_000_000
    tracemalloc.stop()


def test_a_large_screenshot_is_fine(tmp_path):
    path = tmp_path / "wide.png"
    Image.new("1", (7680, 4320)).save(path)
    assert pictures._open(path, "image/png", (100, 100)).size == (7680, 4320)


def test_every_icon_the_window_names_exists_and_no_other_file_is_read(tmp_path, monkeypatch):
    assert {"text", "picture", "link", "file", "code", "star", "starred"} <= pictures.NAMES
    drawn = pictures.icon("link", "ff0000", "24")
    assert any(drawn.pixelColor(x, y).alpha() for x in range(24) for y in range(24))
    (tmp_path / "outside.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"><rect width="1" height="1" fill="red"/></svg>')
    inside = tmp_path / "icons"
    inside.mkdir()
    monkeypatch.setattr(pictures, "ICONS", inside)
    assert pictures.icon("../outside", "ffffff", "8").pixelColor(4, 4).alpha() == 0
