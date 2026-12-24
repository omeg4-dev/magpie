"""Which window opens, and how it is reached when nothing runs yet."""

import subprocess
from types import SimpleNamespace

import pytest

from magpie.config import load
from magpie.window import client


@pytest.fixture(autouse=True)
def _plain(monkeypatch):
    for name in ("MAGPIE_WINDOW", "MAGPIE_CONFIG", "MAGPIE_BUS"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(("line", "window"), [("", "qml"), ('window = "gtk"', "gtk"), ('window = "qml"', "qml"), ('window = "typo"', "qml")])
def test_the_config_decides(tmp_path, monkeypatch, line, window):
    path = tmp_path / "config.toml"
    path.write_text(f'store = "{tmp_path}"\n{line}\n')
    monkeypatch.setenv("MAGPIE_CONFIG", str(path))
    assert client.setting(load(path)) == window
    monkeypatch.setenv("MAGPIE_WINDOW", "gtk")
    assert client.setting(load(path)) == "gtk"


def test_a_sandboxed_window_never_takes_the_real_name(monkeypatch):
    assert client.bus_name() == "dev.omega.MagpieWindow"
    monkeypatch.setenv("MAGPIE_CONFIG", "/tmp/other.toml")
    assert client.bus_name() is None


def test_what_gtk_needed_does_not_reach_the_new_window():
    assert client.clean({"LD_PRELOAD": "x", "MAGPIE_PRELOADED": "1", "HOME": "/h"}) == {"HOME": "/h"}


def test_shown_by_the_one_that_runs():
    calls = []

    def run(argv, **_):
        calls.append(argv)
        return SimpleNamespace(returncode=0)

    assert client.open_window("grid", run=run, spawn=pytest.fail)
    assert len(calls) == 1 and calls[0][-1] == "grid"


def test_the_service_first_then_a_process(monkeypatch):
    started = []

    def run(argv, **_):
        if argv[0] == "systemctl":
            started.append("service")
            return SimpleNamespace(returncode=5)
        return SimpleNamespace(returncode=0 if "process" in started else 1)

    def spawn(argv, env, **_):
        assert "LD_PRELOAD" not in env and argv[-1] == "window"
        started.append("process")
        return object()

    monkeypatch.setenv("LD_PRELOAD", "x")
    assert client.open_window("clipboard", run=run, spawn=spawn)
    assert started == ["service", "process"]


def test_nothing_starts_is_said_so():
    def run(argv, **_):
        raise subprocess.TimeoutExpired(argv, 1)

    assert client.open_window("clipboard", run=run, spawn=lambda *a, **k: object(), wait=0.05) is False
