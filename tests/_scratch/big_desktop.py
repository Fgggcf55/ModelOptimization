"""Run the desktop convert path on one big part and record where it hurts.

The desktop app never calls ``forgebridge.convert``: the GUI starts
``staged.py``, which for a CAD record goes to ``cad_workspace.process`` ->
``part_variant`` -> ``cad_source.baseline`` (BRepMesh + capture) ->
``simplification.simplify_glb`` (tessellate / paving) -> ``_check_layouts``.
``big_probe.py`` measured the mesh; this measures the *pipeline* around it:
how long each stage takes, how much memory it holds, and what the capture
payload actually weighs for a 14 046-face part.

    python tests/_scratch/big_desktop.py load          # one-off: build the workspace
    python tests/_scratch/big_desktop.py apply ngons    # desktop apply, instrumented
    python tests/_scratch/big_desktop.py apply triangles
"""
import ctypes
import json
import os
import sys
import threading
import time
from ctypes import wintypes
from pathlib import Path

sys.path.insert(0, "app")

BIG = Path("D:/moi_capture/_big")
STP = BIG / "nauo1.stp"
FOLDER = BIG / "desk"


def mem():
    class PMC(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                    ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

    k32 = ctypes.WinDLL('kernel32', use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE  # the default c_int truncates the pseudo-handle
    psapi = ctypes.WinDLL('psapi', use_last_error=True)
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(PMC), wintypes.DWORD]
    psapi.GetProcessMemoryInfo.restype = wintypes.BOOL
    pmc = PMC()
    pmc.cb = ctypes.sizeof(PMC)
    psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb)
    return pmc.WorkingSetSize / 2**20, pmc.PeakWorkingSetSize / 2**20, pmc.PeakPagefileUsage / 2**20


class Watch(threading.Thread):
    """One line per second: working set + pagefile, so a spike is not invisible."""

    def __init__(self):
        super().__init__(daemon=True)
        self.peak = 0.
        self.stop = False
        self.t0 = time.perf_counter()

    def run(self):
        while not self.stop:
            ws, _, pf = mem()
            self.peak = max(self.peak, ws)
            print(f"    [t={time.perf_counter()-self.t0:6.1f}s] ws {ws:7.0f} MB  commit {pf:7.0f} MB",
                  flush=True)
            time.sleep(10)


def stage(label, fn):
    """Wrap a pipeline function: log entry, exit, elapsed, memory delta."""
    def inner(*args, **kwargs):
        ws0, _, _ = mem()
        t0 = time.perf_counter()
        print(f"  >> {label} start  ws {ws0:.0f} MB", flush=True)
        try:
            result = fn(*args, **kwargs)
        finally:
            ws1, peak, _ = mem()
            print(f"  << {label} done in {time.perf_counter()-t0:.1f} s  "
                  f"ws {ws1:.0f} MB (delta {ws1-ws0:+.0f})", flush=True)
        return result
    return inner


def patch():
    import forgebridge.cad_source as cs
    import forgebridge.cad_cells as cc
    import forgebridge.simplification as sp

    cs.baseline = stage("baseline(mesh+capture+bind)", cs.baseline)
    cc.capture = stage("capture(BRep->base64)", cc.capture)
    cc.bind = stage("bind(signature->payload)", cc.bind)
    cc.tessellate = stage("tessellate(paving)", cc.tessellate)
    sp.simplify_glb = stage("simplify_glb", sp.simplify_glb)


def load():
    from forgebridge import cad_workspace
    if FOLDER.exists():
        raise SystemExit(f"{FOLDER} already exists; delete it to rebuild")
    t0 = time.perf_counter()
    result = cad_workspace.load(STP, FOLDER)
    print(f"load done in {time.perf_counter()-t0:.1f} s", flush=True)
    print("nodes", result['nodes'], "base triangles", result['base_triangles'], flush=True)
    for row in result['tree']:
        print(f"  [{row['id']}] {row['name']!r} def={row['definition']} faces={row['cad_faces']}", flush=True)
    return 0


def apply(mode):
    from forgebridge import cad_workspace
    patch()
    record = FOLDER / "scene.forgebridge.json"
    doc = json.loads(record.read_text(encoding="utf-8-sig"))
    leaf = [r for r in doc["tree"] if r["cad_faces"]]
    if not leaf:
        raise SystemExit("no leaf part in the record")
    rule = {"ratio": float(os.environ.get("RATIO", "1.0")), "mode": mode}
    edits = {str(r["id"]): rule for r in leaf}
    print(f"apply {rule} to {len(leaf)} part(s)", flush=True)
    watch = Watch()
    watch.start()
    t0 = time.perf_counter()
    try:
        result = cad_workspace.process(record, action="apply", edits=edits)
    finally:
        watch.stop = True
        ws, peak, pf = mem()
        print(f"TOTAL {time.perf_counter()-t0:.1f} s  peak ws {peak:.0f} MB  "
              f"sampled peak {watch.peak:.0f} MB  peak commit {pf:.0f} MB", flush=True)
    for row in result["tree"]:
        if row["cad_faces"]:
            print(f"  [{row['id']}] {row['name']!r} tri {row['triangles']} "
                  f"vert {row['vertices']} fallback {row['cad_fallback']}", flush=True)
    print("scope", result["scope"], flush=True)
    return 0


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "load"
    if not STP.is_file():
        from forgebridge import cad_source  # noqa: F401
        raise SystemExit(f"missing {STP}; run big_extract.py first")
    if cmd == "load":
        return load()
    if cmd == "apply":
        return apply(sys.argv[2] if len(sys.argv) > 2 else "ngons")
    if cmd == "sizes":
        return sizes()
    raise SystemExit(__doc__)


def sizes():
    """What the workspace already holds, without running anything."""
    for name in ("0.xbf",):
        path = FOLDER / "parts" / name
        if path.is_file():
            print(f"{path.name}: {path.stat().st_size/1e6:.1f} MB")
    for path in sorted((FOLDER / "parts").glob("*.json")):
        print(f"{path.name}: {path.stat().st_size/1e6:.1f} MB")
    for path in sorted((FOLDER / "parts").glob("*.glb")):
        print(f"{path.name}: {path.stat().st_size/1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
