"""Pulling and pasting the picture into Electron and Chromium, with real pointer and key events. PASS or FAIL per line.

    RIG_WINDOWS=0 timeout 300 tests/rig/shot/run.sh drop_check.py

The tool is a process of its own; the browsers get throwaway profiles in the rig's folder and no network.
"""
import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from drive import HERE, Under, hyprctl, layers, new_shot, run_dir, shots, wait
from magpie.snap.finish import layout
from stopwatch import Hand

OUT = Path(os.environ["RIG_OUT"])
CALLS = Path(os.environ["RIG_CALLS"])
PAGE = HERE / "drop_page.html"
bad, browsers = [], []


def check(name, ok, *more):
    print("PASS" if ok else "FAIL", name, *more, flush=True)
    bad.extend([] if ok else [name])


def clients():
    return json.loads(hyprctl("-j", "clients"))


def monitors():
    return {m["name"]: (m["x"], m["y"], m["width"] / m["scale"], m["height"] / m["scale"], m["scale"]) for m in json.loads(hyprctl("-j", "monitors"))}


def said(who):
    for c in clients():
        if c["title"].startswith(who + " {"):
            try:
                return json.loads(c["title"][len(who) + 1:])
            except ValueError:
                return None
    return None


def heard(who, after, kind, timeout=4):
    return wait(lambda: (s := said(who)) and s["n"] > after and s["kind"] == kind and s, timeout, 0.05)


def seq(who):
    return (said(who) or {"n": 0})["n"]


def browser(hand, who, monitor):
    """Its own profile folder, stopped by pid at the end."""
    x, y, w, h, _ = monitors()[monitor]
    hand.do(Hand.move(round(x + w / 2), round(y + h / 2)), "s 100")
    hyprctl("dispatch", f'hl.dsp.focus({{ monitor = "{monitor}" }})')
    profile = run_dir() / f"profile-{who}"
    flags = ["--ozone-platform=wayland", f"--user-data-dir={profile}", "--host-resolver-rules=MAP * ~NOTFOUND", "--no-first-run",
             "--disable-sync", "--password-store=basic"]
    url = f"file://{PAGE}#{who}"
    if who.startswith("electron"):
        app = run_dir() / "electron-app"
        app.mkdir(exist_ok=True)
        (app / "main.js").write_text("const {app, BrowserWindow} = require('electron')\n"
                                     "app.whenReady().then(() => new BrowserWindow({width: 900, height: 700, autoHideMenuBar: true})"
                                     f".loadURL({json.dumps(url)}))\n")
        (app / "package.json").write_text('{"name": "drop-target", "main": "main.js"}')
        command = ["/usr/lib/electron44/electron", str(app), *flags]
    else:
        command = ["/usr/bin/chromium", *flags, f"--app={url}"]
    log = open(run_dir() / f"{who}.log", "w")
    p = subprocess.Popen(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
    browsers.append(p)
    ok = wait(lambda: said(who), 25, 0.1)
    c = next((c for c in clients() if c["title"].startswith(who + " {")), None)
    check(f"{who} is up on {monitor}, native Wayland", bool(ok) and c is not None and not c["xwayland"], c and (c["at"], c["size"], c["monitor"]))
    time.sleep(1.0)
    return (c["at"][0] + c["size"][0] // 2, c["at"][1] + c["size"][1] // 2), c


def card(monitor, size):
    x, y, w, h, dpr = monitors()[monitor]
    plan = layout(*size, dpr)
    return (round(x + w - 20 - plan["cw"] / 2), round(y + h - 20 - plan["ch"] / 2)), plan


def up():
    return [m for m, names in layers().items() if "magpie-snap-preview" in names]


def busy():
    return [m for m, names in layers().items() if "magpie-snap" in names]


def take(hand, monitor, settle=0.9):
    """The whole monitor by its key, then Enter. Returns (file, centre of the card)."""
    x, y, w, h, dpr = monitors()[monitor]
    before = shots()
    hand.do(Hand.move(round(x + w * 0.3), round(y + h * 0.3)), "s 80", *Hand.chord("Super+Print"), "s 500", Hand.tap("Return"))
    path = new_shot(before)
    time.sleep(settle)
    size = (round(w * dpr), round(h * dpr))
    return path, card(monitor, size)[0]


def drag(hand, start, end, shot=None, then="u"):
    mid = ((start[0] + end[0]) // 2, (start[1] + end[1]) // 2)
    hand.do(Hand.move(*start), "s 120", "d", "s 60", *Hand.path(start, mid, 250), "s 250")
    if shot:
        subprocess.run(["grim", str(OUT / shot)], check=True)
    hand.do(*Hand.path(mid, end, 250), "s 250", then, "s 150")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()[:12]


def exact(got, path, size, kind):
    if not got or got.get("files") != 1:
        return False
    name, length, mime, w, h, mark = got["items"][0]
    named = name == Path(path).name if kind == "drop" else name.endswith(".png")
    return named and mime == "image/png" and (w, h) == size and mark == sha(path)


def scenario(under, hand):
    native = {"R1": (2560, 1440), "R2": (1920, 1080)}
    e1, c1 = browser(hand, "electron1", "R1")

    def pull(name, source, who, target, picture=None):
        path, at = take(hand, source)
        if not up():
            check(f"{name}: a card to pull", False, path)
            return
        n = seq(who)
        drag(hand, at, target, picture)
        got = heard(who, n, "drop")
        check(f"{name}: one PNG, name and pixels right", exact(got, path, native[source], "drop"), json.dumps(got))
        check(f"{name}: card gone", bool(wait(lambda: not up(), 2)), up())

    if os.environ.get("DROP_PASTE"):
        return pasting(under, hand, e1, c1, native, pull)
    pull("R1 -> electron on R1", "R1", "electron1", e1, "drop-mid.png")
    pull("R2 -> electron on R1", "R2", "electron1", e1, "drop-mid2.png")

    # -- released over nothing, Esc, hover, click (R2 has no window yet) ----------------------------
    x2, y2, w2, h2, _ = monitors()["R2"]
    empty = (round(x2 + w2 * 0.4), round(y2 + h2 * 0.4))
    path, at = take(hand, "R2")
    drag(hand, at, empty)
    time.sleep(0.3)
    print("     released over empty desktop: card up on", up(), "stage", busy())
    check("over nothing: gone within 8 s", bool(wait(lambda: not up(), 8)), up())
    path, at = take(hand, "R2")
    n = seq("electron1")
    hand.do(Hand.move(*at), "s 120", "d", "s 60", *Hand.path(at, e1, 300), "s 250", Hand.tap("Esc"), "s 300", "u", "s 200")
    got = said("electron1")
    print("     Esc during a drag: page", "got a drop" if got["n"] > n and got["kind"] == "drop" else "got nothing", "card", up())
    check("Esc drag: card gone within 8 s", bool(wait(lambda: not up(), 8)), up())
    path, at = take(hand, "R2")
    n = seq("electron1")
    drag(hand, at, e1)
    check("a drag after those still works", exact(heard("electron1", n, "drop"), path, native["R2"], "drop"))

    path, at = take(hand, "R2", settle=0.6)
    hand.do(*Hand.path(empty, at, 150))
    time.sleep(10)
    check("pointer resting 10 s: card stays", up() == ["R2"], up())
    begin = time.monotonic()
    hand.do(*Hand.path(at, empty, 150))
    gone = wait(lambda: not up(), 9, 0.05)
    check("then it leaves a few seconds later", bool(gone), f"{time.monotonic() - begin:.1f} s")

    for label, moves in (("click", ["b"]), ("press, 3 px, release", None)):
        path, at = take(hand, "R2")
        CALLS.write_text("")
        if moves is None:
            moves = ["d", "s 15", Hand.move(at[0] - 2, at[1] - 2), "s 15", "u"]
        hand.do(Hand.move(*at), "s 100", *moves)
        called = wait(lambda: CALLS.exists() and f"xdg-open {path}" in CALLS.read_text(), 3)
        check(f"{label}: opens the file", bool(called), CALLS.read_text().strip()[-100:] if CALLS.exists() else "")
        wait(lambda: not up(), 3)

    # -- at the last moment -------------------------------------------------------------------------
    for late in (5.6, 5.95):
        path, at = take(hand, "R2", settle=0)
        born = time.monotonic()
        hand.do(Hand.move(*at))
        time.sleep(0.6)
        hand.do(*Hand.path(at, empty, 60))           # off again: the clock runs on with what was left
        left = time.monotonic()
        time.sleep(max(0.0, late - 0.7))
        n = seq("electron1")
        was = up()
        hand.do(Hand.move(*at), "s 5", "d", *Hand.path(at, e1, 400), "s 250", "u")
        got = heard("electron1", n, "drop", 3)
        print(f"     drag begun {time.monotonic() - born:.1f} s after saving (card was {was}, pointer left at {left - born:.1f} s):",
              "arrived whole" if exact(got, path, native["R2"], "drop") else f"nothing ({got})", "card now", up())
        wait(lambda: not up(), 8)

    # -- the next screenshot while pulling ----------------------------------------------------------
    path, at = take(hand, "R2")
    n = seq("electron1")
    hand.do(Hand.move(*at), "s 100", "d", "s 60", *Hand.path(at, empty, 250), "s 200", *Hand.chord("Super+Print"), "s 700")
    print("     key during a drag: stage", busy(), "card", up())
    subprocess.run(["grim", str(OUT / "drop-during.png")], check=True)
    before = shots()
    hand.do(*Hand.path(empty, e1, 250), "s 200", "u", "s 300")
    got = said("electron1")
    print("     after release: stage", busy(), "card", up(), "page", "drop" if got["n"] > n else "nothing", "new files", len(shots() - before))
    hand.do(Hand.tap("Return"), "s 800")
    print("     after Enter: stage", busy(), "card", up(), "new files", len(shots() - before))
    hand.do(Hand.tap("Esc"), "s 400")
    check("key during a drag: nothing left behind", not busy(), busy())
    wait(lambda: not up(), 8)
    path, at = take(hand, "R2")
    n = seq("electron1")
    drag(hand, at, e1)
    check("key during a drag: the next drag works", exact(heard("electron1", n, "drop"), path, native["R2"], "drop"))

    pasting(under, hand, e1, c1, native, pull)


def pasting(under, hand, e1, c1, native, pull):
    # -- paste --------------------------------------------------------------------------------------
    def paste(name, who, target, monitor, pause):
        hand.do(Hand.move(*target), "s 80", "b", "s 400")
        before, n = shots(), seq(who)
        keys = [*Hand.chord("Super+Print"), "s 500", Hand.tap("Return")] + ([f"s {pause}"] if pause else []) + Hand.chord("Ctrl+v")
        hand.do(*keys)
        path = new_shot(before)
        got = heard(who, n, "paste", 3)
        right = exact(got, path, native[monitor], "paste")
        if pause < 150:                          # sooner than the target of 150 ms: worth knowing, but not promised
            print(f"     {name}: Ctrl+V {pause} ms after Enter {'works' if right else 'is too early: ' + json.dumps(got)}", flush=True)
        else:
            check(f"{name}: Ctrl+V {pause} ms after Enter", right, json.dumps(got))
        time.sleep(0.5)
        return path

    for pause in (0, 30, 60, 100, 150, 150):
        path = paste("electron1", "electron1", e1, "R1", pause)
    types = subprocess.run(["wl-paste", "-l"], capture_output=True, text=True, timeout=5).stdout.split()
    print("     clipboard types:", types)
    n = seq("electron1")
    hand.do(Hand.move(c1["at"][0] + c1["size"][0] // 2, c1["at"][1] + 50), "s 80", "b", "s 200", *Hand.chord("Ctrl+v"))
    got = heard("electron1", n + 1, "field")
    check("paste into a text field inserts nothing", bool(got) and got["length"] == 0, json.dumps(got))

    def held():
        r = subprocess.run(["wl-paste", "-t", "image/png"], capture_output=True, timeout=5)
        return hashlib.sha256(r.stdout).hexdigest()[:12]

    wait(lambda: not up(), 9)
    check("clipboard after the card is gone", held() == sha(path))
    hand.do(*Hand.chord("Super+Print"), "s 600", Hand.tap("Esc"), "s 500")
    check("clipboard after a cancelled screenshot", held() == sha(path))
    pid = under.pid()
    under.kill()
    check("clipboard after the tool was killed", held() == sha(path), pid)
    under.start(warm=2)
    check("clipboard after it started again", held() == sha(path))

    # -- the second monitor, scale 1.0 --------------------------------------------------------------
    e2, _ = browser(hand, "electron2", "R2")
    pull("R2 -> electron on R2", "R2", "electron2", e2, "drop-mid3.png")
    pull("R1 -> electron on R2", "R1", "electron2", e2)
    for pause in (0, 150):
        paste("electron2", "electron2", e2, "R2", pause)
    wait(lambda: not up(), 9)
    browsers[-1].terminate()
    browsers[-1].wait(10)
    cr, _ = browser(hand, "chromium", "R2")
    pull("R2 -> chromium on R2", "R2", "chromium", cr)
    pull("R1 -> chromium on R2", "R1", "chromium", cr)
    for pause in (0, 150):
        paste("chromium", "chromium", cr, "R2", pause)


under = Under("new").start().bind()
hand = Hand()
try:
    scenario(under, hand)
finally:
    for p in browsers:
        if p.poll() is None:
            p.terminate()
    for p in browsers:
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    under.stop()
    subprocess.run(["wl-copy", "--clear"], timeout=5, capture_output=True)
print("FAILED:" if bad else "all passed", *bad, flush=True)
raise SystemExit(bool(bad))
