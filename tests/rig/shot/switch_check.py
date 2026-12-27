"""The change-over drafts, with real Print keys in the nested session: one screenshot per press, both tools, the switch and the self-test.

    MAGPIE_LIVE=<folder of the drafts> tests/rig/shot/run.sh switch_check.py
"""

import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from stopwatch import Hand  # noqa: E402

LIVE = Path(os.environ.get("MAGPIE_LIVE", Path.home() / ".cache/claude-scratch/magpie/live"))
REAL_HOME = Path.home()
TREE = Path(os.environ["MAGPIE_HOME"])
ROOT = Path(os.environ["MAGPIE_CONFIG"]).parent / "switch"
HOME, BIN, LOG = ROOT / "home", ROOT / "bin", ROOT / "taken"
bad, procs = [], {}


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def script(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


def sh(*args, **env):
    return subprocess.run(args, capture_output=True, text=True, timeout=30, env={**os.environ, **env})


names = [m["name"] for m in __import__("json").loads(sh("hyprctl", "-j", "monitors").stdout)]
assert "R1" in names, "not the nested session: no keys are sent"

# The new process, real, which writes down every screenshot it starts and then drops it.
launcher = ROOT / "new.py"
script(launcher, f'''
from magpie.snap import app, conductor
from PySide6 import QtCore
real = conductor.Conductor.trigger
def trigger(self, mode, press=""):
    was = self.phase
    real(self, mode, press)
    if was == "idle" and self.phase != "idle":
        open("{LOG}", "a").write("new " + mode + "\\n")
        def esc():
            for down in (True, False):
                self.key(0, QtCore.Qt.Key.Key_Escape, "", 0, down, False)
        QtCore.QTimer.singleShot(400, esc)
conductor.Conductor.trigger = trigger
app.main([])
''')
# The old daemon stub on dev.omega.Magpie exposing org.gtk.Actions.shot for gtk mode and selftest.
old_daemon = ROOT / "old_daemon.py"
script(old_daemon, f'''
import signal
import gi
gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib
app = Gio.Application(application_id="dev.omega.Magpie", flags=Gio.ApplicationFlags.FLAGS_NONE)
def startup(_a):
    app.hold()
    act = Gio.SimpleAction.new("shot", GLib.VariantType.new("s"))
    act.connect("activate", lambda _x, mode: open("{LOG}", "a").write("old " + mode.get_string() + "\\n"))
    app.add_action(act)
app.connect("startup", startup)
app.connect("activate", lambda _a: None)
GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, lambda: app.quit() or False)
app.run([])
''')
# The old fallback CLI under the throwaway home (used when both daemons are down).
script(HOME / ".local/bin/magpie", f'#!/bin/sh\necho "old $2" >> "{LOG}"\n')
(HOME / ".local/share").mkdir(parents=True, exist_ok=True)
fonts = HOME / ".local/share/magpie-fonts"
if not fonts.exists() and (REAL_HOME / ".local/share/magpie-fonts").exists():
    fonts.symlink_to(REAL_HOME / ".local/share/magpie-fonts")
(HOME / ".config/hypr").mkdir(parents=True, exist_ok=True)
(HOME / ".config/hypr/screenshot.sh").write_bytes((LIVE / "screenshot.sh").read_bytes())
(HOME / ".config/hypr/screenshot.sh").chmod(0o755)
# A systemctl that starts and stops by pid.
script(BIN / "systemctl", f'''#!/bin/bash
d="{ROOT}"; unit="${{@: -1}}"; unit="${{unit%.service}}"
alive() {{ [ -f "$d/$unit.pid" ] && kill -0 "$(cat "$d/$unit.pid")" 2>/dev/null; }}
stop() {{ alive && kill "$(cat "$d/$unit.pid")"; sleep 0.5; rm -f "$d/$unit.pid"; }}
start() {{
  alive && return
  if [ "$unit" = magpie-shot ]; then
    python3 "{launcher}" >"$d/shot.log" 2>&1 & echo $! > "$d/$unit.pid"
  else
    python3 "{old_daemon}" >"$d/view.log" 2>&1 & echo $! > "$d/$unit.pid"
  fi
}}
case " $* " in
  *" is-active "*) alive;;
  *" restart "*) stop; start;;
  *" disable "*) stop;;
  *) true;;
esac
''')
rules = ROOT / "windowrules.lua"
rules.write_bytes((LIVE / "windowrules.lua").read_bytes())
env = dict(HOME=str(HOME), PATH=f"{BIN}:{os.environ['PATH']}", MAGPIE_SHOT_RULES=str(rules), MAGPIE_SELFTEST_QUICK="1",
           MAGPIE_SELFTEST=str(TREE / "tests/shot-selftest.sh"), MAGPIE_SHOT_CLIENT=str(HOME / ".config/hypr/screenshot.sh"))
os.environ.pop("MAGPIE_SHOT", None)
os.environ.update(env)
Path(os.environ["RIG_SHOTS"]).mkdir(exist_ok=True)
wrapper = ROOT / "client.sh"
keep = [*env, "MAGPIE_CONFIG", "MAGPIE_SHOT_BUS", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "WAYLAND_DISPLAY", "PYTHONPATH"]
script(wrapper, "#!/bin/sh\n" + "".join(f'export {k}="{os.environ[k]}"\n' for k in keep if k in os.environ) + f'exec "{HOME}/.config/hypr/screenshot.sh" "$@"\n')
keys = (LIVE / "keys.lua").read_text().replace("~/.config/hypr/screenshot.sh", str(wrapper))
hand = Hand()
for bind in ("CONTROL + Print", "SUPER + Print", "ALT + Print", "CONTROL + SHIFT + Print"):
    sh("hyprctl", "eval", f'hl.unbind("{bind}")')
# The sender first, with a bind of no consequence.
proof = ROOT / "proof"
proof.unlink(missing_ok=True)
LOG.unlink(missing_ok=True)
sh("hyprctl", "eval", f"hl.bind('CONTROL + Print', hl.dsp.exec_cmd('echo k >> {proof}'))")
hand.do(*Hand.chord("Ctrl+Print"))
time.sleep(0.6)
check("the sender presses a plain bind", proof.exists())
sh("hyprctl", "eval", 'hl.unbind("CONTROL + Print")')


def lua(label, text):
    done = sh("hyprctl", "eval", "do end\n" + text)
    errors = sh("hyprctl", "configerrors").stdout.strip()
    check(label, done.stdout.strip() == "ok" and errors in ("", "no errors"), done.stdout.strip()[:200], errors[:200])


lua("windowrules.lua loads, no config errors", (LIVE / "windowrules.lua").read_text())
lua("keys.lua loads, no config errors", 'local mainMod = "SUPER"\n' + keys)

# What the key really puts on the event socket.
tap = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
tap.connect(f"{os.environ['XDG_RUNTIME_DIR']}/hypr/{os.environ['HYPRLAND_INSTANCE_SIGNATURE']}/.socket2.sock")
tap.settimeout(0.3)
hand.do(*Hand.chord("Ctrl+Print"))
heard, end = b"", time.monotonic() + 1.5
while time.monotonic() < end:
    try:
        heard += tap.recv(65536)
    except TimeoutError:
        pass
tap.close()
events = [x for x in heard.decode(errors="replace").split("\n") if x.startswith("custom>>magpie-shot,")]
check("socket2 carries the numbered event", len(events) == 1 and re.fullmatch(r"custom>>magpie-shot,\d+-\d+,region", events[0]) is not None, events)

CHORD = {"region": "Ctrl+Print", "monitor": "Super+Print", "all": "Alt+Print"}


def press(label, who):
    for mode, chord in CHORD.items():
        LOG.write_text("")
        hand.do(*Hand.chord(chord))
        time.sleep(1.8)
        got = LOG.read_text().split("\n")[:-1]
        check(f"{label}: {mode}, one screenshot", got == [f"{who} {mode}"], got)


def switch(tool):
    done = sh(str(TREE / "tools/shot-switch.sh"), tool)
    check(f"switch to {tool}, self-test passes", done.returncode == 0 and "all checks passed" in done.stdout,
          "" if done.returncode == 0 else done.stdout + done.stderr)


try:
    config = Path(os.environ["MAGPIE_CONFIG"])
    config.write_text(config.read_text() + "# a comment that stays\n")
    switch("qml")
    press("new", "new")
    os.kill(int((ROOT / "magpie-shot.pid").read_text()), signal.SIGKILL)
    time.sleep(0.5)
    press("new one killed", "old")
    switch("gtk")
    press("gtk", "old")
    switch("qml")
    press("qml again", "new")
    switch("qml")
    switch("gtk")
    check("comment kept", "# a comment that stays" in config.read_text())
    switch("qml")
    trial = (LIVE / "trial.lua").read_text()
    for round_ in ("added", "added again"):
        lua(f"trial {round_}", trial)
        LOG.write_text("")
        hand.do(*Hand.chord("Ctrl+Shift+Print"))
        time.sleep(1.8)
        got = LOG.read_text().split("\n")[:-1]
        check(f"trial {round_}: Ctrl+Shift+Print, one screenshot", got == ["new region"], got)
        sh("hyprctl", "eval", 'hl.unbind("CONTROL + SHIFT + Print")')
        LOG.write_text("")
        hand.do(*Hand.chord("Ctrl+Shift+Print"))
        time.sleep(1.2)
        check(f"trial {round_}: removed, nothing happens", LOG.read_text() == "", LOG.read_text())
    press("after the trial", "new")
    done = sh(str(wrapper), "--selftest")
    check("screenshot.sh --selftest passes", done.returncode == 0 and "all checks passed" in done.stdout, done.stdout)
    rules.write_text("-- nothing\n")
    done = sh(str(TREE / "tests/shot-selftest.sh"))
    check("planted: rule missing is named", done.returncode == 1 and "FAIL  layer rule" in done.stdout, done.stdout)
    rules.write_bytes((LIVE / "windowrules.lua").read_bytes())
    os.kill(int((ROOT / "magpie-shot.pid").read_text()), signal.SIGKILL)
    time.sleep(0.3)
    done = sh(str(TREE / "tests/shot-selftest.sh"))
    check("planted (qml): dead service is named",
          done.returncode == 1 and "FAIL  magpie-shot service running" in done.stdout and "FAIL  magpie-shot answers on the bus" in done.stdout,
          done.stdout)
    switch("gtk")
    os.kill(int((ROOT / "magpie-view.pid").read_text()), signal.SIGTERM)
    time.sleep(0.3)
    done = sh(str(TREE / "tests/shot-selftest.sh"))
    check("planted (gtk): dead daemon is named",
          done.returncode == 1 and "FAIL  magpie-view daemon running" in done.stdout,
          done.stdout)
finally:
    for bind in ("CONTROL + Print", "SUPER + Print", "ALT + Print", "CONTROL + SHIFT + Print"):
        sh("hyprctl", "eval", f'hl.unbind("{bind}")')
    for pid in ROOT.glob("*.pid"):
        try:
            os.kill(int(pid.read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass
sys.exit(bool(bad))
