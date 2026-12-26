"""`magpie doctor`: restart the resident window when it has died."""

from types import SimpleNamespace

import pytest

from magpie.cli import alive, cmd_doctor


def _runner(ping_ok: bool, restart_ok: bool = True):
    calls = []

    def run(cmd, **_kw):
        calls.append(cmd[0])
        if cmd[0] == "gdbus":
            return SimpleNamespace(returncode=0 if ping_ok else 1)
        if cmd[0] == "systemctl":
            return SimpleNamespace(returncode=0 if restart_ok else 1)
        return SimpleNamespace(returncode=0)

    return run, calls


@pytest.fixture(autouse=True)
def _no_choice_from_outside(monkeypatch):
    monkeypatch.delenv("MAGPIE_WINDOW", raising=False)
    monkeypatch.delenv("MAGPIE_CONFIG", raising=False)
    monkeypatch.delenv("MAGPIE_SHOT", raising=False)


NEW, OLD = SimpleNamespace(window="qml", shot="qml"), SimpleNamespace(window="gtk", shot="gtk")


def test_living_processes_are_left_alone():
    run, calls = _runner(ping_ok=True)
    assert cmd_doctor(NEW, [], run=run) == 0
    assert calls == ["gdbus", "gdbus"]


def test_the_old_window_is_one_process_only():
    run, calls = _runner(ping_ok=True)
    assert cmd_doctor(OLD, [], run=run) == 0
    assert calls == ["gdbus"]


def test_dead_processes_are_restarted_and_the_user_told():
    run, calls = _runner(ping_ok=False)
    assert cmd_doctor(NEW, [], run=run) == 0
    assert calls == ["gdbus", "systemctl", "notify-send"] * 2


def test_only_the_dead_one_is_restarted():
    restarted = []

    def run(cmd, **_kw):
        if cmd[0] == "systemctl":
            restarted.append(cmd[-1])
        return SimpleNamespace(returncode=1 if "dev.omega.MagpieWindow" in cmd else 0)

    assert cmd_doctor(NEW, [], run=run) == 0
    assert restarted == ["magpie-window.service"]


@pytest.mark.parametrize(("window", "shot", "units"), [
    ("qml", "qml", ["magpie-window", "magpie-shot"]), ("qml", "gtk", ["magpie-view", "magpie-window"]),
    ("gtk", "qml", ["magpie-view", "magpie-shot"]), ("gtk", "gtk", ["magpie-view"])])
def test_each_choice_needs_its_own_processes(window, shot, units):
    """Nothing is started that the config has no use for: the GTK process holds a lot of memory."""
    restarted = []

    def run(cmd, **_kw):
        if cmd[0] == "systemctl":
            restarted.append(cmd[-1].removesuffix(".service"))
        return SimpleNamespace(returncode=1 if cmd[0] == "gdbus" else 0)

    assert cmd_doctor(SimpleNamespace(window=window, shot=shot), [], run=run) == 0
    assert restarted == units


def test_failed_restart_is_a_failure():
    run, _ = _runner(ping_ok=False, restart_ok=False)
    assert cmd_doctor(NEW, [], run=run) == 1


def test_missing_gdbus_counts_as_dead():
    def boom(*_a, **_k):
        raise OSError("no gdbus")
    assert alive(boom) is False
