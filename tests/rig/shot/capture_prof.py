"""Where a grab's time goes. CAPTURE_NATIVE=<folder with an instrumented copy of native/> prints the C side's marks."""
import os
import statistics
import time
from pathlib import Path

from magpie.snap import capture

if os.environ.get("CAPTURE_NATIVE"):
    capture.NATIVE = Path(os.environ["CAPTURE_NATIVE"])
source = capture.Source()
source._warming.join(30)
time.sleep(3)
for pause in (0.2, 0.0):
    lib, total, asked = [], [], []
    for _ in range(20):
        time.sleep(pause + 0.0017)
        begin = time.perf_counter()
        source.lib.grab()
        lib.append((time.perf_counter() - begin) * 1000)
    for _ in range(20):
        time.sleep(pause + 0.0017)
        begin = time.perf_counter()
        source.grab()
        total.append((time.perf_counter() - begin) * 1000)
        begin = time.perf_counter()
        capture._Asked().join()
        asked.append((time.perf_counter() - begin) * 1000)
    print(f"pause {pause}: library {statistics.median(lib):.2f} ms, Source.grab {statistics.median(total):.2f} ms, Hyprland alone {statistics.median(asked):.2f} ms")
