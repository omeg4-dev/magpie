"""The README's clip: one screenshot from the key to the corner, on an invented desktop, filmed from the nested output.

    MAGPIE_RIG=<folder> tests/rig/up.sh
    MAGPIE_RIG=<folder> RIG_BARE=1 tests/rig/shot/run.sh demo.py

Writes <rig>/out/demo.mp4 (60 fps) and <rig>/out/demo.gif (960 px wide). R1 is set to 1600x1000 at 1.25 for it.
Every name and number on the screen is made up.
"""
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

QML = b"""
import QtQuick
import QtQuick.Window
import org.kde.layershell 1.0 as LayerShell
Window {
    visible: false; color: "#1c2030"
    LayerShell.Window.scope: "rig-desktop"
    LayerShell.Window.layer: LayerShell.Window.LayerBottom
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    Rectangle { anchors.fill: parent; gradient: Gradient {
        GradientStop { position: 0; color: "#2b3356" } GradientStop { position: 0.6; color: "#6a4c6e" } GradientStop { position: 1; color: "#d98c6a" } } }
}
"""
TRAIL = b"""
import QtQuick
import QtQuick.Window
Window {
    visible: true; title: "Trail notes"; color: "#f6f2ea"
    Column { x: 34; y: 30; spacing: 14
        Text { font.family: "Inter"; text: "Sunday: Lantern Ridge"; font.pixelSize: 30; font.bold: true; color: "#2d2a32" }
        Text { font.family: "Inter"; text: "11.4 km  \\u00b7  420 m up  \\u00b7  about four hours"; font.pixelSize: 16; color: "#7a7280" }
        Item { width: 1; height: 8 }
        Repeater { model: ["08:10   Bus to Foxglove Mill", "09:00   Up past the old quarry", "10:45   Heron Pond, breakfast",
                           "12:30   Ridge path, bring a jacket", "14:20   Soup at the Copper Kettle"]
            Row { required property string modelData; spacing: 14
                Rectangle { width: 16; height: 16; radius: 5; color: "transparent"; border.color: "#b4552f"; border.width: 2; anchors.verticalCenter: parent.verticalCenter }
                Text { font.family: "Inter"; text: modelData; font.pixelSize: 18; color: "#3c3842" } } }
    }
}
"""
CHART = b"""
import QtQuick
import QtQuick.Window
Window {
    visible: true; title: "Rain outlook"; color: "#202532"
    Text { font.family: "Inter"; x: 34; y: 30; text: "Rain outlook"; font.pixelSize: 26; font.bold: true; color: "#eceef5" }
    Text { font.family: "Inter"; x: 34; y: 68; text: "Chance per hour, Sunday"; font.pixelSize: 15; color: "#9aa0b4" }
    Row { x: 34; y: 120; spacing: 14
        Repeater { model: [12, 8, 10, 18, 26, 74, 55, 22]
            Column { required property int modelData; required property int index; spacing: 8
                Item { width: 42; height: 230
                    Rectangle { anchors.bottom: parent.bottom; width: 42; height: parent.modelData === undefined ? 0 : 1; color: "transparent" }
                    Rectangle { anchors.bottom: parent.bottom; width: 42; radius: 8; height: modelData * 3; color: modelData > 60 ? "#f0a36b" : "#6f86c9" } }
                Text { font.family: "Inter"; width: 42; horizontalAlignment: Text.AlignHCenter; text: (8 + index) + ":00"; font.pixelSize: 13; color: "#9aa0b4" } } } }
}
"""


def desktop() -> None:
    os.environ.update(QT_QPA_PLATFORM="wayland")
    os.environ.pop("QT_WAYLAND_SHELL_INTEGRATION", None)
    from PySide6 import QtCore, QtGui, QtQml

    app = QtGui.QGuiApplication(["rig-demo"])
    engine, kept = QtQml.QQmlEngine(), []
    for n, source in enumerate((QML, TRAIL, CHART)):
        component = QtQml.QQmlComponent(engine)
        component.setData(source, QtCore.QUrl())

        def make(component=component, full=n == 0):
            win = component.create()
            assert win is not None, component.errorString()
            if full:
                win.resize(app.primaryScreen().geometry().size())
                win.show()
            kept.append(win)

        QtCore.QTimer.singleShot(n * 250, make)
    QtCore.QTimer.singleShot(900, lambda: print("ready", flush=True))
    app.exec()


def main() -> int:
    from drive import Under, press, tidy
    from stopwatch import Hand, monitors, tied

    monitors()                                                    # refuses any session but the nested one
    out = Path(os.environ["RIG_OUT"])
    subprocess.run(["hyprctl", "eval", 'hl.monitor({ output = "R1", mode = "1600x1000@60", position = "0x0", scale = 1.25 })'], check=True)
    time.sleep(1.0)
    ground = subprocess.Popen([sys.executable, __file__, "--desktop"], stdout=subprocess.PIPE, text=True, preexec_fn=tied)
    under = film = hand = None
    try:
        assert ground.stdout.readline().strip() == "ready"
        time.sleep(0.8)
        tidy()
        under = Under("new").start().bind()
        hand = Hand()
        hand.do(Hand.move(1279, 799), "s 600")                    # this desk draws its pointer into every capture; in the corner nobody sees it
        subprocess.run(["hyprctl", "dismissnotify"], check=True, stdout=subprocess.DEVNULL)
        raw = out / "demo-raw.mp4"
        film = subprocess.Popen(["wf-recorder", "-y", "-D", "-o", "R1", "-r", "60", "-c", "libx264", "-p", "crf=12", "-p", "preset=veryfast", "-f", str(raw)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, preexec_fn=tied)
        time.sleep(0.9)
        press(hand, "region")
        # over the right window, then the left one: the frame springs
        hand.do("s 450", *Hand.path((1279, 799), (900, 330), 400, 4, True), "s 250", *Hand.path((900, 330), (330, 340), 500, 4, True), "s 350")
        # drag a region around the list
        hand.do(*Hand.path((330, 340), (30, 140), 350, 4, True), "s 150", "d", *Hand.path((30, 140), (590, 470), 650, 4, True), "s 120", "u", "s 550")
        hand.do(Hand.tap("a"), "s 250", *Hand.path((590, 470), (500, 420), 250, 4, True), "d", *Hand.path((500, 420), (355, 362), 450, 4, True), "u", "s 300")
        hand.do(Hand.tap("t"), "s 150", *Hand.path((355, 362), (518, 418), 250, 4, True), "d", "s 50", "u", "s 200")
        for letter in "rain":
            hand.do(Hand.tap(letter), "s 90")
        hand.do("s 250", Hand.tap("Return"), "s 450")
        hand.do(Hand.tap("Return"))
        time.sleep(1.6)
        film.send_signal(signal.SIGINT)
        film.wait(timeout=10)
    finally:
        if film and film.poll() is None:
            film.kill()
        if under:
            under.stop()
        if hand:
            hand.stop()
        ground.terminate()
        tidy()
    start = os.environ.get("DEMO_FROM", "0.5")
    mp4, gif = out / "demo.mp4", out / "demo.gif"
    ff = ["ffmpeg", "-y", "-loglevel", "error"]
    subprocess.run([*ff, "-ss", start, "-i", str(raw), "-vf", "fps=60,format=yuv420p", "-crf", "20", str(mp4)], check=True)
    subprocess.run([*ff, "-i", str(mp4), "-vf", "fps=30,scale=960:-1:flags=lanczos,split[a][b];[a]palettegen=max_colors=192:stats_mode=diff[p];"
                    "[b][p]paletteuse=dither=bayer:bayer_scale=4:diff_mode=rectangle", "-loop", "0", str(gif)], check=True)
    print(f"mp4 {mp4}\ngif {gif} {gif.stat().st_size / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    if "--desktop" in sys.argv:
        desktop()
    else:
        sys.exit(main())
