"""Product numbers for one definition: tessellation, then the n-gon layout.

    FB_TURN_PCT=100 ./runtime/python.exe tests/_scratch/def_prod.py 11
"""
import os
import shutil
import sys
import time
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
    pct = os.environ.get("FB_TURN_PCT", "90")
    print("def %d  turn percentile %s" % (ident, pct))
    calls = []
    original = C.tessellate

    def spy(model, pos, tri, rate, settings):
        result = original(model, pos, tri, rate, settings)
        calls.append((result[0], result[1], result[2], dict(result[3])))
        return result

    C.tessellate = spy
    try:
        from forgebridge.cad_source import baseline
        from forgebridge.simplification import simplify_glb
        from forgebridge.surface_settings import surface_settings

        out = HERE / "_out"
        out.mkdir(parents=True, exist_ok=True)
        base = out / ("ratio_base%d.glb" % ident)
        t0 = time.perf_counter()
        b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
        print("source tris %d verts %d (%.1fs)"
              % (b["triangles"], b["vertices"], time.perf_counter() - t0))
        work = out / ("defprod%d_%s.glb" % (ident, pct))
        if work.exists():
            work.unlink()
        shutil.copyfile(base, work)
        t0 = time.perf_counter()
        rep = simplify_glb(
            work, 1.0, lambda *a, **k: None,
            cad_surfaces=b["surfaces"],
            default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
            reference_span=1.0, cad_wiring=True,
        )
        print("tris %d verts %d area %.4f method %s (%.1fs)"
              % (rep["output_triangles"], rep["output_vertices"],
                 rep.get("area_output", 0.0), rep["method"],
                 time.perf_counter() - t0))
        print("  open %s nonmanifold %s reached %s unreachable %s fallback %s"
              % (rep.get("open_edges"), rep.get("nonmanifold_edges"),
                 rep.get("target_reached"), rep.get("target_unreachable"),
                 [r.get("cad_fallback_reason") for r in rep["primitives"]
                  if r.get("cad_fallback_reason")]))
    finally:
        C.tessellate = original

    if not calls:
        print("no CAD tessellation")
        return
    p, t, n, record = calls[-1]
    runs = record.get("cad_runs")
    print("  tess angle %s tris %d verts %d"
          % (record["cad_parameters"]["angle_deg"], len(t), len(p)))
    if runs is None:
        return
    odd = sum(1 for run in runs if run[0] in ("grid", "pole") and run[1] % 2)
    print("  runs %d, odd grid runs %d" % (len(runs), odd))
    t0 = time.perf_counter()
    try:
        layout = T.build_topology(p, n, t, "ngons", cad_runs=runs)
    except Exception as exc:  # noqa: BLE001
        print("  LAYOUT FAILED %s: %s" % (type(exc).__name__, exc))
        return
    widths = np.array([len(q) for q in layout.polygons])
    counts = dict(zip(*[x.tolist() for x in np.unique(widths, return_counts=True)]))
    print("  layout polygons %d tris %d folds-kept-as-triangles %s (%.1fs)"
          % (len(layout.polygons), layout.metrics["output_triangles"],
             layout.metrics.get("alternate_diagonal_folds_kept_as_triangles"),
             time.perf_counter() - t0))
    print("  widths 3:%d 4:%d other:%d"
          % (counts.get(3, 0), counts.get(4, 0),
             sum(v for k, v in counts.items() if k not in (3, 4))))

    # How the grid runs came out: cells kept whole, cells collapsed to a triangle.
    whole = lone = odd = 0
    offset = 0
    for run in runs:
        if run[0] != "grid":
            offset += run[1]
            continue
        if run[1] % 2:
            odd += 1
        cell = 0
        while cell < run[1]:
            ring = None
            if cell + 1 < run[1]:
                ring = T._group_ring(t[offset + cell:offset + cell + 2])
                if ring is not None and len(ring) != 4:
                    ring = None
            if ring is not None:
                whole += 1
                cell += 2
            else:
                lone += 1
                cell += 1
        offset += run[1]
    print("  grid cells %d whole, %d collapsed to a triangle (%d odd runs)"
          % (whole, lone, odd))


if __name__ == "__main__":
    main()
