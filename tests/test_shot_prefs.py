"""shot.json is shared: whoever writes must keep what the others wrote."""

import json

from magpie.shot import prefs


def test_writers_keep_each_others_keys(tmp_path):
    prefs.put(tmp_path, platform="apple")
    prefs.put(tmp_path, arrow_style="puffy")
    prefs.put(tmp_path, platform="google")
    assert json.loads((tmp_path / "shot.json").read_text()) == {
        "platform": "google", "arrow_style": "puffy"}


def test_unknown_or_missing_values_fall_back(tmp_path):
    assert prefs.get("arrow_style", ("a", "b"), "a", tmp_path) == "a"
    prefs.put(tmp_path, arrow_style="gone in the next version")
    assert prefs.get("arrow_style", ("a", "b"), "a", tmp_path) == "a"
    prefs.put(tmp_path, arrow_style="b")
    assert prefs.get("arrow_style", ("a", "b"), "a", tmp_path) == "b"


def test_a_broken_file_is_not_fatal(tmp_path):
    (tmp_path / "shot.json").write_text("[1, 2")
    assert prefs.get("platform", None, None, tmp_path) is None
    prefs.put(tmp_path, platform="apple")
    assert prefs.get("platform", None, None, tmp_path) == "apple"


def test_the_emoji_picker_keeps_the_styles(tmp_path, monkeypatch):
    from types import SimpleNamespace

    from magpie.shot import emojipicker

    monkeypatch.setattr(emojipicker, "STATE", tmp_path)
    prefs.put(tmp_path, arrow_style="marker", circle_style="plain")
    emojipicker.EmojiPicker._save_platform(SimpleNamespace(platform=SimpleNamespace(id="google")))
    assert prefs.get("arrow_style", None, None, tmp_path) == "marker"
    assert prefs.get("circle_style", None, None, tmp_path) == "plain"
    assert prefs.get("platform", None, None, tmp_path) == "google"
