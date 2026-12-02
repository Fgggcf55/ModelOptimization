"""Where does def 11's odd grid run come from?

Runs the production tessellation with the turn percentile at its maximum and
records, per face, how many triangles each route emitted, whether the grid run
is an even number of cells, and how many triangles the sliver cull removed from
that run.

    FB_TURN_PCT=100 ./runtime/python.exe tests/_scratch/d11_odd.py 11
"""
import os
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

os.environ.setdefault("FB_TURN_PCT", "100")

from forgebridge import cad_cells as C  # noqa: E402

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"

faces_log = []
sliver_log = []


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    turn = os.environ.get("FB_TURN_PCT")
    print("turn percentile", turn)

    original_grid = C._grid_mesh
    original_sliver = C._sliver_mask

    def grid(surf, bounds, reverse, sides, samples):
        p, t, n = original_grid(surf, bounds, reverse, sides, samples)
        odd = len(t) % 2
        paired = False
        if len(t) >= 2:
            paired = (len(t) % 2 == 0
                      and np.array_equal(t[::2, 0], t[1::2, 0])
                      and np.array_equal(t[::2, 2], t[1::2, 1]))
        shape = (sides[2]["cells"], sides[0]["cells"]) if sides else (0, 0)
        faces_log.append(
            (len(faces_log), "grid", len(t), len(p), odd, paired, shape,
             len(sides) if sides else 0)
        )
        return p, t, n

    def sliver(p, t):
        keep = original_sliver(p, t)
        sliver_log.append((len(t), int((~keep).sum())))
        return keep

    C._grid_mesh = grid
    C._sliver_mask = sliver

    from forgebridge import topology as T
    original_layout = T._cad_layout
    layout_log = []

    def layout(pos, norm, tri, mode, runs, metrics):
        kinds = {}
        for run in runs:
            key = (run[0], run[1] % 2)
            kinds[key] = kinds.get(key, 0) + 1
        layout_log.append((mode, len(tri), kinds))
        print("[layout] mode %s tris %d runs %s" % (mode, len(tri), kinds))
        return original_layout(pos, norm, tri, mode, runs, metrics)

    T._cad_layout = layout

    from forgebridge.cad_source import baseline
    from forgebridge.simplification import simplify_glb
    from forgebridge.surface_settings import surface_settings

    out = HERE / "_out"
    out.mkdir(parents=True, exist_ok=True)
    base = out / ("ratio_base%d.glb" % ident)
    b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
    surfaces = b["surfaces"]
    print("source tris=%d verts=%d" % (b["triangles"], b["vertices"]))
    work = out / ("d11turn%s.glb" % turn)
    if work.exists():
        work.unlink()
    import shutil
    shutil.copyfile(base, work)
    try:
        rep = simplify_glb(
            work, 1.0, lambda *a, **k: None,
            cad_surfaces=surfaces,
            default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
            reference_span=1.0, cad_wiring=True,
        )
        print("OK tris %d verts %d method %s"
              % (rep["output_triangles"], rep["output_vertices"], rep["method"]))
        for key in ("area_source", "area_output", "open_edges", "nonmanifold_edges"):
            if key in rep:
                print("  %-18s %s" % (key, rep[key]))
        print("  fallback", [(r.get("name"), r.get("cad_fallback_reason"))
                             for r in rep["primitives"]
                             if r.get("cad_fallback_reason")])
        for r in rep["primitives"]:
            par = r.get("cad_parameters") or {}
            print("  prim tris %6d angle %s %s"
                  % (r.get("triangles", 0), par.get("angle_deg"),
                     {k: v for k, v in par.items()
                      if k in ("target_unreachable", "refined_for_budget",
                               "angle_refined_from_deg", "lightest_step_deg")}))
    except Exception as exc:  # noqa: BLE001
        print("FAILED %s: %s" % (type(exc).__name__, exc))
    finally:
        C._grid_mesh = original_grid
        C._sliver_mask = original_sliver

    print("\nper-face grid runs (%d):" % len(faces_log))
    odd_faces = []
    for index, kind, count, points, odd, paired, shape, nsides in faces_log[:12]:
        flag = "ODD" if odd else ("shift" if not paired else "")
        print("  face %3d  %-4s tris %6d pts %6d cells %s %s"
              % (index, kind, count, points, shape, flag))
    for index, kind, count, points, odd, paired, shape, nsides in faces_log:
        flag = "ODD" if odd else ("shift" if not paired else "")
        if flag:
            odd_faces.append((index, count, points, shape, flag))
    print("odd runs:", len([f for f in faces_log if f[4]]),
          "shifted:", len([f for f in faces_log if not f[4] and not f[5]]))
    print("odd sample:", odd_faces[:6])
    print("sliver culls:", [(n, c) for n, c in sliver_log if c])


if __name__ == "__main__":
    main()
