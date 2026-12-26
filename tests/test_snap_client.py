"""Which tool takes the picture, and that a key press leads to one whatever is running."""

import subprocess
from types import SimpleNamespace

import pytest

from magpie.config import load
from magpie.snap import client


@pytest.fixture(autouse=True)
def _plain(monkeypatch):
    for name in ("MAGPIE_SHOT", "MAGPIE_CONFIG", "MAGPIE_SHOT_BUS"):
        monkeypatch.delenv(name, raising=False)


@pytest.mark.parametrize(("line", "tool"), [("", "qml"), ('shot = "gtk"', "gtk"), ('shot = "qml"', "qml"), ('shot = "typo"', "qml")])
def test_the_config_decides(tmp_path, monkeypatch, line, tool):
    path = tmp_path / "config.toml"
    path.write_text(f'store = "{tmp_path}"\n{line}\n')
    assert client.setting(load(path)) == tool
    monkeypatch.setenv("MAGPIE_SHOT", "gtk")
    assert client.setting(load(path)) == "gtk"


def test_a_sandbox_never_takes_the_real_name(monkeypatch):
    assert client.bus_name() == "dev.omega.MagpieShot"
    monkeypatch.setenv("MAGPIE_CONFIG", "/tmp/other.toml")
    assert client.bus_name() is None


def test_the_running_one_gets_mode_and_press():
    calls = []

    def run(argv, **_):
        calls.append(argv)
        return SimpleNamespace(returncode=0)

    assert client.shoot("monitor", "7-3", run=run, spawn=pytest.fail)
    assert len(calls) == 1 and calls[0][-2:] == ["monitor", "7-3"]


def test_the_service_first_then_a_process(monkeypatch):
    started = []

    def run(argv, **_):
        if argv[0] == "systemctl":
            started.append(argv[-1])
            return SimpleNamespace(returncode=5)
        return SimpleNamespace(returncode=0 if "process" in started else 1)

    def spawn(argv, env, **_):
        assert "LD_PRELOAD" not in env and argv[-1] == "snap"
        started.append("process")
        return object()

    monkeypatch.setenv("LD_PRELOAD", "x")
    assert client.shoot("region", run=run, spawn=spawn)
    assert started == ["magpie-shot.service", "process"]


def test_a_dead_tool_hands_over_to_the_old_one(monkeypatch, capsys):
    monkeypatch.setattr(client, "shoot", lambda *_a: False)
    assert client.shot(["all"]) is None
    assert "using the old one" in capsys.readouterr().err


def test_the_old_tool_is_asked_for(monkeypatch):
    monkeypatch.setenv("MAGPIE_SHOT", "gtk")
    monkeypatch.setattr(client, "shoot", pytest.fail)
    assert client.shot(["region"]) is None


@pytest.mark.parametrize(("argv", "asked"), [([], ("region", "")), (["all"], ("all", "")), (["monitor:now"], ("monitor:now", "")), (["nonsense"], ("region", "")),
                                             (["region", "5-1"], ("region", "5-1"))])
def test_what_is_asked_for(monkeypatch, argv, asked):
    got = []
    monkeypatch.setattr(client, "shoot", lambda *a: got.append(a) or True)
    assert client.shot(argv) == 0 and got == [asked]


def test_nothing_starts_is_said_so():
    def run(argv, **_):
        raise subprocess.TimeoutExpired(argv, 1)

    assert client.shoot("region", run=run, spawn=lambda *a, **k: object(), wait=0.05) is False
