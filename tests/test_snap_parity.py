"""Parity of the new screenshot tool against the old GTK one, for everything that needs no display."""
import os
import subprocess
import sys
import time
from datetime import datetime
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import cairo
import pytest
import shiboken6
from PIL import Image
from PySide6 import QtCore, QtGui

from magpie import cli, config
from magpie.shot import crop, editor as old_editor, emoji, grab, output, prefs, shapes, upscale
from magpie.shot.model import Arrow, Badge, Blur, Ellipse, Highlighter, Line, Pen, Pixelate, Rect, Redact, Sticker, Text, Tool
from magpie.snap import board, capture, client, conductor, finish, tools
from magpie.snap.choose import Choose
from magpie.snap.dress import Look
from magpie.snap.provider import Provider
from magpie.store import Store

app = QtGui.QGuiApplication.instance() or QtGui.QGuiApplication(["magpie"])
K, M = QtCore.Qt.Key, QtCore.Qt.KeyboardModifier
LEFT, RIGHT, MIDDLE = 1, 2, 4
SHIFT, CTRL = M.ShiftModifier.value, M.ControlModifier.value
ALTGR = M.GroupSwitchModifier.value


def _surface(w=400, h=300, rgb=(0.9, 0.9, 0.9)):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    ctx = cairo.Context(s)
    ctx.set_source_rgb(*rgb)
    ctx.paint()
    ctx.set_source_rgb(0.1, 0.2, 0.3)
    for x in range(0, w, 40):
        ctx.rectangle(x, 0, 8, h)
    ctx.fill()
    s.flush()
    return s


class _Shot:
    pw, ph = 1200, 800

    def __init__(self):
        self.whole = _surface(self.pw, self.ph)

    def cut(self, box):
        x, y, w, h = box
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        ctx = cairo.Context(out)
        ctx.set_source_surface(self.whole, -x, -y)
        ctx.paint()
        out.flush()
        return out


@pytest.fixture(autouse=True)
def _isolated_state(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    for name in ("MAGPIE_SHOT", "MAGPIE_CONFIG", "MAGPIE_SHOT_BUS", "MAGPIE_QUIET"):
        monkeypatch.delenv(name, raising=False)


# -- CLI, client, config, sandbox ---------------------------------------------------------------------------

def test_cli_shot_routes_through_client_and_falls_back_to_old(monkeypatch):
    ran = []
    monkeypatch.setattr("magpie.ui.app.run", lambda argv: ran.append(argv) or 0)
    assert cli.main(["shot", "monitor"]) == 0
    assert ran == [["magpie", "shot", "monitor"]]

    monkeypatch.setattr(client, "shoot", lambda *_a: False)
    assert client.shot(["all"]) is None


def test_cli_modes_and_settings(tmp_path, monkeypatch):
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(f'store = "{tmp_path / "store"}"\nshot = "gtk"\nshot_sound = false\nshot_animation = false\n')
    loaded = config.load(cfg_path)
    assert loaded.shot == "gtk" and not loaded.shot_sound and not loaded.shot_animation
    assert client.setting(loaded) == "gtk"
    monkeypatch.setenv("MAGPIE_SHOT", "qml")
    assert client.setting(loaded) == "qml"

    seen = []
    monkeypatch.setattr(client, "shoot", lambda *a: seen.append(a) or True)
    for argv, want in ((["region"], ("region", "")), (["monitor"], ("monitor", "")), (["all"], ("all", "")),
                       (["monitor:now"], ("monitor:now", "")), (["all:now"], ("all:now", "")), (["other"], ("region", "")),
                       (["region", "42"], ("region", "42"))):
        assert client.shot(argv) == 0
        assert seen[-1] == want


def test_sandbox_bus_isolation(monkeypatch):
    assert client.bus_name() == "dev.omega.MagpieShot"
    monkeypatch.setenv("MAGPIE_CONFIG", "/tmp/demo.toml")
    assert client.bus_name() is None
    assert client.shot(["region"]) is None
    monkeypatch.setenv("MAGPIE_SHOT_BUS", "dev.omega.MagpieShotTest")
    assert client.bus_name() == "dev.omega.MagpieShotTest"


# -- choosing logic parity ----------------------------------------------------------------------------------

def test_choose_window_priority_and_click_empty():
    s = capture.Shot("R1", 0, 0, 1000, 800, 1000, 800, 1.0, True, 1, bytearray(1000 * 800 * 4), 4000)
    wins = [
        grab.Window(50, 50, 400, 300, False, 0, "tiled-new"),
        grab.Window(50, 50, 400, 300, False, 2, "tiled-old"),
        grab.Window(100, 100, 120, 120, True, 5, "floating"),
    ]
    c = Choose()
    chosen = []
    c.chosen.connect(lambda i, box: chosen.append((i, tuple(box))))
    c.arm([s], wins, None)
    # Floating wins over tiled even with higher focus_rank
    c.press(0, 150, 150, 0)
    c.release(0, 151, 151, 0)
    assert chosen == [(0, (100, 100, 120, 120))]

    # Empty space click (< 4 logical px) does nothing
    chosen.clear()
    c.arm([s], wins, None)
    c.press(0, 700, 700, 0)
    c.release(0, 702, 702, 0)
    assert chosen == [] and not c.dragging


def test_choose_backwards_drag_and_modifiers():
    s = capture.Shot("R1", 0, 0, 1000, 800, 1250, 1000, 1.25, True, 1, bytearray(1250 * 1000 * 4), 5000)
    c = Choose()
    chosen = []
    c.chosen.connect(lambda i, box: chosen.append((i, tuple(box))))
    c.arm([s], [], None)
    c.press(0, 500, 400, 0)
    c.motion(0, 300, 200, 0)
    c.release(0, 300, 200, 0)
    assert chosen == [(0, (375, 250, 250, 250))]

    # Keypad Enter on release takes the monitor
    whole = []
    c.whole.connect(whole.append)
    c.arm([s], [], (10, 10))
    assert c.key(0, int(K.Key_Enter), "", 0, True, False) and whole == []
    assert c.key(0, int(K.Key_Enter), "", 0, False, False) and whole == [0]


# -- editor state, defaults, persistence, options -----------------------------------------------------------

def _new_board(box=(100, 100, 600, 400), dpr=1.0, fitted=False):
    b = board.Board(Provider(), Look())
    shot = _Shot()
    b.open(shot.cut(box), origin=box[:2], room=(1200, 800), dpr=dpr, shot=None if fitted else shot, fitted=fitted)
    return b, shot


def test_old_editor_constants_match_new_board():
    assert board.SIZES == old_editor.SIZES
    assert board.MARK_SIZES == old_editor.MARK_SIZES
    assert board.STYLED == old_editor.STYLED
    assert board.DEFAULT_COLOR == old_editor.DEFAULT_COLOR
    assert board.ZOOM_STEP == old_editor.ZOOM_STEP
    assert tools.MAX_UPSCALED_PIXELS == old_editor.MAX_UPSCALED_PIXELS
    assert tools.shows("select") == {"style": False, "colour": False, "size": False, "fill": False, "any": False}
    assert tools.shows("redact") == {"style": False, "colour": True, "size": False, "fill": False, "any": True}
    assert tools.shows("blur") == {"style": False, "colour": False, "size": True, "fill": False, "any": True}
    assert tools.shows("pixelate") == {"style": False, "colour": False, "size": True, "fill": False, "any": True}
    assert tools.shows("ellipse") == {"style": True, "colour": True, "size": True, "fill": True, "any": True}
    assert tools.shows("rect") == {"style": False, "colour": True, "size": True, "fill": True, "any": True}


def test_default_colours_and_per_tool_memory_and_prefs():
    b, _ = _new_board()
    assert b.tool == "select" and b.colour == 0
    b.setTool("highlighter")
    assert b.colour == 2
    b.setColour(4)
    b.setTool("redact")
    assert b.colour == 8
    b.setTool("highlighter")
    assert b.colour == 4
    b.setTool("arrow")
    b.setStyle("puffy")
    b.setTool("ellipse")
    b.setStyle("marker")
    # Tool, colour_index, size_index and fill are NOT written to shot.json (same as old)
    assert prefs.get("arrow_style") == "puffy"
    assert prefs.get("circle_style") == "marker"
    assert prefs.get("tool") is None and prefs.get("colour") is None

    # Platform saved in shot.json does not clobber styles
    e = tools.Tools(b, Provider(), Look()).emoji_
    if len(e.platforms) >= 2:
        e.pickPlatform(e.platforms[1].id)
        assert prefs.get("platform") == e.platforms[1].id
        assert prefs.get("arrow_style") == "puffy" and prefs.get("circle_style") == "marker"


def test_shift_constraints_and_all_mark_handles_and_layer_order():
    b, _ = _new_board()
    # Arrow Shift -> 45-degree straight
    b.setTool("arrow")
    b.press(150, 150, LEFT, 0)
    b.move(350, 290, SHIFT)
    b.release(350, 290, SHIFT)
    arrow = b.doc.items[0]
    assert isinstance(arrow, Arrow)
    assert abs(abs(arrow.p1[0] - arrow.p0[0]) - abs(arrow.p1[1] - arrow.p0[1])) < 1e-6 or arrow.p1[1] == pytest.approx(arrow.p0[1])
    # Straight line: c1 and c2 lie collinearly on the segment p0..p1
    assert arrow.c1[0] == pytest.approx(arrow.p0[0] + (arrow.p1[0] - arrow.p0[0]) / 3)
    assert arrow.c1[1] == pytest.approx(arrow.p0[1] + (arrow.p1[1] - arrow.p0[1]) / 3)

    # Mid handle bends arrow; p1 handle with Shift snaps
    mid = arrow.handles()["mid"]
    b.press(100 + mid[0], 100 + mid[1], LEFT, 0)
    b.move(100 + mid[0], 100 + mid[1] - 40, 0)
    b.release(100 + mid[0], 100 + mid[1] - 40, 0)
    assert arrow.c1 is not None

    # Layer order: clicking lower item in Select raises it to top
    b.setTool("rect")
    b.press(160, 160, LEFT, 0); b.move(260, 260, 0); b.release(260, 260, 0)
    b.press(180, 180, LEFT, 0); b.move(280, 280, 0); b.release(280, 280, 0)
    r1, r2 = b.doc.items[1], b.doc.items[2]
    b.setTool("select")
    b.press(160, 200, LEFT, 0); b.release(160, 200, 0)
    assert b.doc.items[-1] is r1 and not b.canRedo and b.selected is r1

    # Selecting a coloured mark syncs colour swatch; Blur/Pixelate do not
    b.setColour(5)
    b.setTool("blur")
    b.press(300, 200, LEFT, 0); b.move(400, 280, 0); b.release(400, 280, 0)
    blur = b.doc.items[-1]
    assert isinstance(blur, Blur)
    b.setSize(3)
    assert blur.strength > 10

    # Pen single-click leaves a dot; right-click does nothing
    b.setTool("pen")
    b.press(450, 300, RIGHT, 0); b.release(450, 300, RIGHT)
    assert b.doc.items[-1] is blur
    b.press(450, 300, LEFT, 0); b.release(450, 300, LEFT)
    assert isinstance(b.doc.items[-1], Pen) and len(b.doc.items[-1].points) == 1


def test_blur_and_redact_render_isolated_and_baked():
    b, _ = _new_board((0, 0, 200, 160))
    # Redact underneath blur must not bleed into blur
    b.setTool("redact")
    b.press(0, 0, LEFT, 0); b.move(200, 160, 0); b.release(200, 160, 0)
    b.setTool("blur")
    b.press(40, 40, LEFT, 0); b.move(120, 120, 0); b.release(120, 120, 0)
    png = b.renderer.export_png(b.items())
    import io
    im = Image.open(io.BytesIO(png)).convert("RGB")
    # Outside blur, redact is black (0, 0, 0); inside blur, original pixels were blurred not black
    assert im.getpixel((10, 10)) == (0, 0, 0)
    assert im.getpixel((80, 80)) != (0, 0, 0)


def test_keypad_zoom_and_enter_and_touchpad_pan():
    b = board.Board(Provider(), SimpleNamespace(motion=False))
    shot = _Shot()
    b.open(shot.cut((100, 100, 600, 400)), origin=(100, 100), room=(1200, 800), dpr=1.0, shot=shot)
    saved = []
    b.saved.connect(lambda: saved.append(True))

    kp = int(M.KeypadModifier.value)
    assert b.key(0, int(K.Key_Plus), "+", kp, True, False) and b.zoom == 115
    assert b.key(0, int(K.Key_Minus), "-", kp, True, False) and b.zoom == 100
    assert b.key(0, int(K.Key_Plus), "+", kp, True, False) and b.zoom == 115
    assert b.key(0, int(K.Key_0), "0", kp, True, False) and b.zoom == 100

    # Ctrl+scroll zooms; plain touchpad pixelDelta pans
    b.wheel(300, 200, 0, 120, 0, 12, CTRL)
    assert b.zoom == 115
    b.fit()
    b.wheel(300, 200, 0, 26, 0, 10, 0)
    assert b.zoom == 100 and b.frameRect.y() == 110

    # KP_Enter saves on release
    b.key(0, int(K.Key_Enter), "\r", kp, True, False)
    assert saved == []
    b.key(0, int(K.Key_Enter), "\r", kp, False, False)
    assert saved == [True]


def test_crop_handles_move_and_switch_tool_drops_crop():
    b, _ = _new_board((0, 0, 400, 300))
    b.setTool("crop")
    b.press(50, 50, LEFT, 0); b.move(250, 200, 0); b.release(250, 200, 0)
    assert b.cropping and b.crop.box() == (50, 50, 200, 150)
    # Move inside
    b.press(150, 125, LEFT, 0); b.move(170, 135, 0); b.release(170, 135, 0)
    assert b.crop.box() == (70, 60, 200, 150)
    # Edge handle 'w'
    b.press(70, 135, LEFT, 0); b.move(30, 135, 0); b.release(30, 135, 0)
    assert b.crop.box() == (30, 60, 240, 150)
    # Switching away drops pending crop
    b.setTool("select")
    assert not b.cropping


def test_more_popup_enter_matches_old():
    b, _ = _new_board()
    saved = []
    b.saved.connect(lambda: saved.append(True))
    t = tools.Tools(b, Provider(), Look())
    t.openMore()
    assert t.popup == "more"
    # Old editor.py:1430 swallows Enter when More is open and does NOT save!
    handled_press = t.key(0, int(K.Key_Return), "\r", 0, True, False)
    if not handled_press:
        b.key(0, int(K.Key_Return), "\r", 0, True, False)
    handled_release = t.key(0, int(K.Key_Return), "\r", 0, False, False)
    if not handled_release:
        b.key(0, int(K.Key_Return), "\r", 0, False, False)
    assert t.popup == "" and saved == [], f"Enter with More open saved instead of just closing More (saved={saved})"


def test_de_altgr_brackets_and_shift_digits():
    b, _ = _new_board()
    b.setSize(1)
    # German keyboard: AltGr+8 sends Key_BracketLeft with GroupSwitchModifier, AltGr+9 sends Key_BracketRight
    b.key(0, int(K.Key_BracketRight), "]", ALTGR, True, False)
    assert b.size == 2
    b.key(0, int(K.Key_BracketLeft), "[", ALTGR, True, False)
    assert b.size == 1
    # Shift+0 on German keyboard sends "=" -> zoom in
    b.key(0, int(K.Key_Equal), "=", SHIFT, True, False)
    assert b.zoom == 115
    # Shift+1..9 send shifted symbols (! " § ...), not digits, so colour does not change (same as old)
    b.key(0, int(K.Key_Exclam), "!", SHIFT, True, False)
    assert b.colour == 0


# -- finish, delivery, fallback notification, conductor -----------------------------------------------------

def test_fallback_notification_and_collision_and_monitor_all_now(tmp_path, monkeypatch):
    monkeypatch.setattr(output, "_is_usable", lambda root, is_mount: False)
    cfg = SimpleNamespace(shots_root=tmp_path / "missing", shots_fallback=tmp_path / "pics", store=tmp_path / "store", shot_sound=False)
    now = datetime(2026, 12, 27, 0, 30, 0)

    j1 = finish.Job(1)
    j1.png = b"png1"
    told = []
    finish.write(j1, cfg, now, say=lambda *a: told.append(("alarm", a)), tell=lambda s: told.append(("notify", s)))
    assert j1.path == cfg.shots_fallback / "2026-12" / "27-12-2026--00-30-00.png"
    assert told == [("notify", output.Saved(j1.path, True))]

    j2 = finish.Job(2)
    j2.png = b"png2"
    finish.write(j2, cfg, now, say=lambda *a: None, tell=lambda s: None)
    assert j2.path == cfg.shots_fallback / "2026-12" / "27-12-2026--00-30-00-1.png"

    # Old notify() formats fallback message identically
    seen_cmds = []
    output.notify(
        output.Saved(j1.path, True),
        spawn=lambda target, daemon=True: SimpleNamespace(start=target),
        run=lambda cmd, **k: seen_cmds.append(cmd) or subprocess.CompletedProcess(cmd, 0, stdout=""),
    )
    assert any("Screenshot saved to Pictures" in c and "Drive is not mounted" in "\n".join(c) for c in seen_cmds)


def test_conductor_press_dedup_and_retrigger_cancels(tmp_path, monkeypatch):
    from pathlib import Path
    from PySide6 import QtQml
    qml_engine = QtQml.QQmlEngine()
    prov = Provider()
    look = Look()
    qml_engine.addImageProvider("magpie", prov)
    screen_name = app.screens()[0].name()

    class FakeSource:
        def grab(self):
            return [capture.Shot(screen_name, 0, 0, 200, 150, 200, 150, 1.0, True, 1, bytearray(200 * 150 * 4), 800)]

        def windows(self, shots):
            return []

        def pointer(self):
            return (10, 10)

    c = conductor.Conductor(app, qml_engine, prov, look, source=FakeSource())
    ch, bd = Choose(prov, look), board.Board(prov, look)
    tl = tools.Tools(bd, prov, look)
    fin = finish.Finish(None, prov, look)
    root = qml_engine.rootContext()
    for name, obj in (("ui", look), ("snap", c), ("choose", ch), ("board", bd), ("tools", tl), ("finish", fin)):
        root.setContextProperty(name, obj)
    try:
        c.build(Path("src/magpie/snap/qml"), ch, bd, tl, fin)
        c.trigger("region", "dup-1")
        c._hide.stop()
        assert c.phase == "choose"
        # Same press id ignored
        c.trigger("region", "dup-1")
        assert c.phase == "choose"
        # Different press id while choosing cancels (same as old Session._abandon)
        c.trigger("region", "dup-2")
        assert c.phase == "leave"
        c._gone()
        assert c.phase == "idle"
        # all:now saves directly without entering choose/edit
        called = []
        fin.now = lambda surf: called.append((surf.get_width(), surf.get_height()))
        c.trigger("all:now", "dup-3")
        assert c.phase == "idle" and called == [(200, 150)]
    finally:
        fin.wait()
        if c.editor is not None:
            c.editor.setParentItem(None)
            shiboken6.delete(c.editor)
            c.editor = None
        for stage in c.stages:
            stage.win.close()
            shiboken6.delete(stage.win)
        c.stages.clear()
        shiboken6.delete(qml_engine)
        shiboken6.delete(fin)


# -- what else the old editor did -------------------------------------------------------------------------------

def test_pinch_and_ctrl_fingers_zoom():
    b = board.Board(Provider(), SimpleNamespace(motion=False))
    shot = _Shot()
    b.open(shot.cut((100, 100, 600, 400)), origin=(100, 100), room=(1200, 800), dpr=1.0, shot=shot)
    b.pinch(1, 300, 200, True)
    b.pinch(2.0, 300, 200, False)
    assert b.zoom == 200
    b.fit()
    b.wheel(300, 200, 0, 26, 0, 10, 0)            # two fingers: the picture slides
    b.wheel(300, 200, 0, 26, 0, 10, CTRL)         # with Ctrl they zoom
    assert b.zoom > 100


def test_text_loses_its_trailing_newlines_and_fill_and_size_stay_for_the_next_picture():
    b, shot = _new_board()
    b.setTool("text")
    b.press(150, 150, LEFT, 0); b.release(150, 150, 0)
    b.typed("ab\n\n", 4)
    b.finishText()
    assert b.doc.items[0].text == "ab"
    b.setTool("rect")
    b.setFill(True)
    b.setSize(3)
    b.close()
    b.open(shot.cut((100, 100, 600, 400)), origin=(100, 100), room=(1200, 800), dpr=1.0, shot=shot)
    assert b.fill and b.size == 3 and b.tool == "select" and not b.doc.items


def test_a_grab_that_fails_is_said_and_the_key_works_again(monkeypatch):
    told = []
    monkeypatch.setattr(conductor, "alarm", lambda *a: told.append(a))
    hidden = []
    c = SimpleNamespace(_start=lambda mode, now: (_ for _ in ()).throw(RuntimeError("no screen")), _abandon=lambda: hidden.append(True),
                        app=None)
    conductor.Conductor._try(c, "region", False, False)
    assert hidden == [True] and told == [("Screenshot failed", "no screen")]
