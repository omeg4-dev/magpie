"""What the source costs in memory, and how long the first press waits."""
import time


def rss():
    with open("/proc/self/status") as status:
        return int(next(line for line in status if line.startswith("VmRSS")).split()[1]) / 1024


print(f"start {rss():.0f} MB")
from magpie.snap import capture  # noqa: E402

print(f"imported {rss():.0f} MB")
source = capture.Source()
source._warming.join(30)
print(f"warm {rss():.0f} MB, {len(source.lib.maps)} mappings, {sum(len(m) for m in source.lib.maps.values()) / 2**20:.0f} MB of buffers")
begin = time.perf_counter()
shots = source.grab()
print(f"first grab after warming {(time.perf_counter() - begin) * 1000:.1f} ms")
for _ in range(50):
    shots = source.grab()
print(f"50 grabs {rss():.0f} MB")
capture.compose(shots)
shots[0].cut((0, 0, shots[0].pw, shots[0].ph))
print(f"after compose and cut {rss():.0f} MB")
