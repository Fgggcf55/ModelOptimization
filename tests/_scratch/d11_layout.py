"""Reproduce the layout failure for one definition at one turn percentile.

Tessellates through the product path (``simplify_glb``), then builds the n-gon
topology from the recorded runs -- the stage the product reaches on export, and
the one that refuses an odd grid run.

    FB_TURN_PCT=100 ./runtime/python.exe tests/_scratch/d11_layout.py 11
"""
import os
import shutil
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

from forgebridge import cad_cells as C  # noqa: E402
from forgebridge import topology as T  # noqa: E402

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    print("turn percentile", os.environ.get("FB_TURN_PCT", "90"))

    calls = []
    original = C.tessellate

    def spy(model, pos, tri, rate, settings):
        result = original(model, pos, tri, rate, settings)
        # ``simplify_glb`` moves the runs out of the record into the primitive's
        # extras, so keep our own reference to them.
        record = dict(result[3])
        calls.append((pos, tri, (result[0], result[1], result[2], record)))
        return result

    C.tessellate = spy
    try:
        from forgebridge.cad_source import baseline
        from forgebridge.simplification import simplify_glb
        from forgebridge.surface_settings import surface_settings

        out = HERE / "_out"
        out.mkdir(parents=True, exist_ok=True)
        base = out / ("ratio_base%d.glb" % ident)
        b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
        work = out / ("d11layout%d.glb" % ident)
        if work.exists():
            work.unlink()
        shutil.copyfile(base, work)
        rep = simplify_glb(
            work, 1.0, lambda *a, **k: None,
            cad_surfaces=b["surfaces"],
            default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
            reference_span=1.0, cad_wiring=True,
        )
        print("source tris %d" % len(calls[0][1]) if calls else "no tessellate call")
        print("tris %d verts %d method %s"
              % (rep["output_triangles"], rep["output_vertices"], rep["method"]))
    finally:
        C.tessellate = original

    if not calls:
        return
    pos, tri, result = calls[-1]
    p, t, n, record = result
    runs = record["cad_runs"]
    print("tess tris %d verts %d angle %s"
          % (len(t), len(p), record["cad_parameters"]["angle_deg"]))
    odd = [(i, run[0], run[1]) for i, run in enumerate(runs)
           if run[0] in ("grid", "pole") and run[1] % 2]
    print("odd runs:", len(odd), odd[:6])
    try:
        layout = T.build_topology(p, n, t, "ngons", cad_runs=runs)
        print("layout OK polygons %d tris %d"
              % (len(layout.polygons), layout.metrics["output_triangles"]))
        widths = np.array([len(q) for q in layout.polygons])
        print("  polygon widths", dict(zip(*np.unique(widths, return_counts=True))))
    except Exception as exc:  # noqa: BLE001
        print("LAYOUT FAILED %s: %s" % (type(exc).__name__, exc))


if __name__ == "__main__":
    main()
