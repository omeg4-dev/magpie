"""snap/capture.py without a compositor: cutting, "all monitors", the fake desktop, which windows count, and grim when the library fails."""
import io

import numpy
import pytest
from PIL import Image

from magpie.shot import grab
from magpie.snap import capture


def shot(name="A", x=0, y=0, pw=40, ph=20, scale=1.0, colour=(10, 20, 30), fourth=0, pad=0) -> capture.Shot:
    stride = pw * 4 + pad
    data = bytearray(stride * ph)
    px = numpy.frombuffer(data, numpy.uint8).reshape(ph, stride)
    px[:, :pw * 4] = numpy.tile(numpy.array([colour[2], colour[1], colour[0], fourth], numpy.uint8), pw)
    return capture.Shot(name, x, y, round(pw / scale), round(ph / scale), pw, ph, scale, False, 1, data, stride)


def pixels(surface) -> numpy.ndarray:
    return numpy.frombuffer(surface.get_data(), numpy.uint32).reshape(surface.get_height(), surface.get_stride() // 4)


def test_cut_is_an_opaque_copy_of_the_box():
    s = shot(pad=12)
    s.data[5 * s.stride + 7 * 4:5 * s.stride + 8 * 4] = bytes([1, 2, 3, 0])
    out = s.cut((7, 5, 10, 4))
    assert (out.get_width(), out.get_height()) == (10, 4)
    assert pixels(out)[0, 0] == 0xFF030201 and pixels(out)[1, 1] == 0xFF0A141E
    assert (pixels(out) >> 24 == 0xFF).all()
    s.data[5 * s.stride + 7 * 4] = 99
    assert pixels(out)[0, 0] == 0xFF030201


def test_cut_stays_inside_the_picture():
    out = shot().cut((30, 15, 100, 100))
    assert (out.get_width(), out.get_height()) == (10, 5)


def test_hex_and_image():
    s = shot(pad=8)
    assert s.hex(3, 4) == "#0a141e" and s.hex(1000, 1000) == "#0a141e"
    image = s.image()
    assert (image.width(), image.height(), image.pixel(39, 19)) == (40, 20, 0x000A141E | 0xFF000000)


def test_image_keeps_its_memory():
    image = shot(fourth=255).image()
    assert image.pixel(5, 5) == 0xFF0A141E


def test_compose_places_and_scales_like_grim():
    one = shot("A", 0, 0, 2560, 1440, 1.25, (200, 0, 0))
    two = shot("B", 2048, 0, 1920, 1080, 1.0, (0, 200, 0))
    out = capture.compose([one, two])
    assert (out.get_width(), out.get_height()) == (4960, 1440)
    px = pixels(out)
    assert px[0, 0] == 0xFFC80000 and px[1439, 2559] == 0xFFC80000
    assert px[0, 2560] == 0xFF00C800 and px[1349, 4959] == 0xFF00C800     # 1080 lines at 1.25
    assert px[1350, 2560] == 0xFF000000                                   # no monitor there


def test_compose_with_a_monitor_left_of_and_above_the_first():
    out = capture.compose([shot("A", 0, 0, colour=(1, 1, 1)), shot("B", -40, -20, colour=(2, 2, 2))])
    assert (out.get_width(), out.get_height()) == (80, 40)
    assert pixels(out)[0, 0] == 0xFF020202 and pixels(out)[20, 40] == 0xFF010101 and pixels(out)[0, 79] == 0xFF000000


def test_fake_desktop_comes_back_as_saved(tmp_path, monkeypatch):
    shots = [shot("A", fourth=255), shot("B", 40, 0, colour=(5, 6, 7), fourth=255)]
    windows = [grab.Window(1, 2, 3, 4, True, 0, "w")]
    capture.save_fake(tmp_path, shots, windows, (11, 12))
    monkeypatch.setenv("MAGPIE_FAKE_SCREEN", str(tmp_path))
    fake = capture.source()
    again = fake.grab()
    assert isinstance(fake, capture.FakeSource)
    assert [(s.name, s.x, s.pw, s.ph, s.data) for s in again] == [(s.name, s.x, s.pw, s.ph, s.data) for s in shots]
    assert fake.windows(again) == windows and fake.pointer() == (11, 12)


def monitor(name="A", workspace=1, special=0, x=0, pw=2560, ph=1440, scale=1.25, **more):
    return {"name": name, "x": x, "y": 0, "width": pw, "height": ph, "scale": scale, "focused": x == 0, "activeWorkspace": {"id": workspace},
            "specialWorkspace": {"id": special}, **more}


def client(workspace=1, title="", floating=False, rank=0, **more):
    return {"at": [10, 20], "size": [300, 200], "workspace": {"id": workspace}, "title": title, "floating": floating,
            "focusHistoryID": rank, "mapped": True, "hidden": False, **more}


def test_monitors_in_logical_and_native_sizes():
    one, turned = capture._monitors([monitor(), monitor("B", 2, x=2048, pw=1920, ph=1080, scale=1.0, transform=1), monitor(disabled=True)])[:2]
    assert (one["width"], one["height"], one["workspace"]) == (2048, 1152, 1)
    assert (turned["width"], turned["height"]) == (1080, 1920)


def test_windows_that_can_be_seen():
    mons = capture._monitors([monitor(special=-98)])
    got = capture._windows([client(title="seen", rank=2), client(2, "elsewhere"), client(title="hidden", hidden=True),
                            client(title="unmapped", mapped=False), client(title="flat", size=[0, 5]), client(-98, "special", rank=5),
                            client(-99, "other special"), client(title="floating", floating=True, rank=1), {"broken": 1}], mons)
    assert [w.title for w in got] == ["seen", "special", "floating"]
    assert grab.window_at(got, 50, 50).title == "special"                 # it lies over the others
    assert grab.window_at([w for w in got if w.title != "special"], 50, 50).title == "floating"


class Broken:
    def grab(self):
        raise OSError("gone")


def test_grim_when_the_library_fails(monkeypatch, capsys):
    monkeypatch.setattr(capture.Source, "_warm", lambda self: None)
    monkeypatch.setattr(capture, "_said", set())
    answers = {"monitors": [monitor(pw=40, ph=20, scale=1.0), monitor("B", x=40, pw=40, ph=20, scale=1.0), monitor("C", x=80)],
               "clients": [client()], "cursorpos": {"x": 7, "y": 8}}
    monkeypatch.setattr(capture, "hyprland", answers.get)
    asked = []

    def run(command, **_):
        asked.append(command)
        ppm = io.BytesIO()
        Image.new("RGB", (40, 20), (9, 8, 7)).save(ppm, "PPM")
        ok = "C" not in command
        return type("Done", (), {"returncode": 0 if ok else 1, "stdout": ppm.getvalue() if ok else b"", "stderr": b"no such output"})()

    monkeypatch.setattr(capture.subprocess, "run", run)
    source = capture.Source()
    source.lib = Broken()
    shots = source.grab()
    assert [s.name for s in shots] == ["A", "B"]                          # C gives nothing by either way
    assert sorted(c[c.index("-o") + 1] for c in asked) == ["A", "B", "C"]
    assert shots[1].x == 40 and shots[1].hex(0, 0) == "#090807" and shots[0].data[3] == 255
    assert source.pointer() == (7, 8) and len(source.windows(shots)) == 1
    source.grab()
    assert capsys.readouterr().err.count("quick capture failed") == 1     # said once


def test_no_picture_at_all_is_an_error(monkeypatch):
    monkeypatch.setattr(capture.Source, "_warm", lambda self: None)
    monkeypatch.setattr(capture, "hyprland", {"monitors": [monitor()]}.get)
    monkeypatch.setattr(capture, "_grim_all", lambda names: {})
    with pytest.raises(grab.GrabError):
        capture.Source().grab()
