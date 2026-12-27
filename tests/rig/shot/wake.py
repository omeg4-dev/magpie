"""Where a press after a pause spends its time, from inside."""
import os, sys, time, subprocess, ctypes
from magpie.snap import app as program
from PySide6 import QtCore
QtD = QtCore.Qt.ConnectionType.DirectConnection
if "norest" in sys.argv: program.REST_MS = 10**8
if os.environ.get("RIG_RHI"): os.environ["QSG_RHI_BACKEND"] = os.environ["RIG_RHI"]
program.lean()
p = program.Program()
marks = []
t = [0.0]
nv = ctypes.CDLL("libnvidia-ml.so.1"); nv.nvmlInit_v2(); dev = ctypes.c_void_p(); nv.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
def cpu():
    f = sorted(int(open(f"/sys/devices/system/cpu/cpu{n}/cpufreq/scaling_cur_freq").read()) // 1000 for n in range(os.cpu_count()))
    return f"cpu {f[0]}-{f[-1]} MHz load {os.getloadavg()[0]:.1f}"
def spin():
    a = time.perf_counter(); x = 0
    for i in range(60000): x += i
    return (time.perf_counter() - a) * 1000
def gpu():
    st, gr, me, ge = (ctypes.c_uint() for _ in range(4))
    nv.nvmlDeviceGetPerformanceState(dev, ctypes.byref(st)); nv.nvmlDeviceGetClockInfo(dev, 0, ctypes.byref(gr)); nv.nvmlDeviceGetClockInfo(dev, 2, ctypes.byref(me))
    nv.nvmlDeviceGetCurrPcieLinkGeneration(dev, ctypes.byref(ge))
    return f"P{st.value} {gr.value}/{me.value} MHz pcie{ge.value}"
def m(name): marks.append((name, (time.monotonic() - t[0]) * 1000))
grab = p.snap.source.grab
def g():
    m("grab>"); r = grab(); m("grab<"); return r
p.snap.source.grab = g
if os.environ.get("NOPIC"):
    from PySide6 import QtGui
    from magpie.snap import capture as _c
    _c.Shot.image = lambda self, _i=[]: QtGui.QImage(8, 8, QtGui.QImage.Format.Format_RGB32)
from magpie.snap import capture
run0 = capture._Asked.run
def run(self):
    m("asked>"); run0(self); m("asked<")
capture._Asked.run = run
def wrap_lib():
    lib = p.snap.source.lib
    lg = lib.grab
    def grab2(*a, **k):
        m("cap>"); r = lg(*a, **k); m("cap<"); return r
    lib.grab = grab2
def hook(st):
    w = st.win
    for sig in ("beforeSynchronizing", "beforeRendering", "afterRendering", "frameSwapped", "sceneGraphInitialized"):
        getattr(w, sig).connect(lambda s=sig, n=st.name: m(f"{n}.{s}"), QtD)
    sh = st.show
    def show(on):
        if on: m(f"{st.name}.show")
        sh(on)
    st.show = show
gaps = [float(a) for a in sys.argv[1:] if a.replace(".", "").isdigit()] or [1, 13, 1, 13, 1, 13]
def steps():
    yield 2.0
    for st in p.snap.stages: hook(st)
    wrap_lib()
    p.snap.trigger("region", "w"); yield .5
    p.snap.cancel(); yield .5
    print('gap api', p.snap.stages[0].win.rendererInterface().graphicsApi(), flush=True)
    for i, gap in enumerate(gaps):
        yield gap
        state = gpu() + ' ' + cpu()
        marks.clear(); t[0] = time.monotonic()
        p.snap.trigger("region", f"x{i}")
        m("trigger returns"); yield .4; after = spin()
        seen, out = set(), []
        for n, v in marks:
            if n not in seen and not any(k in n for k in ("Rendering", "Synchron", "returns", "R2")): seen.add(n); out.append(f"{n} {v:.1f}")
        print(f"gap {gap:4.1f}s [{state}]: " + " | ".join(out) + f" || spin {after:.1f} ms", flush=True)
        p.snap.cancel(); yield .4
    os._exit(0)
gen = steps(); clock = QtCore.QTimer(singleShot=True)
def step():
    clock.start(round(next(gen) * 1000))
clock.timeout.connect(step)
def broken(*w):
    sys.__excepthook__(*w); os._exit(1)
sys.excepthook = broken
QtCore.QTimer.singleShot(0, p.snap.warm); QtCore.QTimer.singleShot(100, step)
p.app.exec()
