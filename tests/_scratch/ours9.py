"""Build Hull4 (def 9) at the default automatic angle and report the mesh.

Leaves the result in ``_out/now9.glb`` so a comparison figure can reuse it, and
prints the numbers the handover table quotes: triangles, vertices, area, open
edges and the route each face took.
"""
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
OUT = HERE / "_out"


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    name = sys.argv[2] if len(sys.argv) > 2 else "now9"
    OUT.mkdir(parents=True, exist_ok=True)
    from forgebridge.cad_source import baseline
    from forgebridge.simplification import simplify_glb
    from forgebridge.surface_settings import surface_settings

    base = OUT / ("ratio_base%d.glb" % ident)
    # Always rebuild: the record carries the CAD surface table the wiring needs,
    # and a stale GLB from an earlier session has no such thing.
    b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
    surfaces = b["surfaces"]
    print("source tris=%d verts=%d" % (b["triangles"], b["vertices"]))
    work = OUT / (name + ".glb")
    if work.exists():
        work.unlink()
    shutil.copyfile(base, work)
    t0 = time.perf_counter()
    rep = simplify_glb(
        work, 1.0, lambda *a, **k: None,
        cad_surfaces=surfaces,
        default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
        reference_span=1.0, cad_wiring=True,
    )
    print("tris %d verts %d actual %.3f method %s (%.1fs)"
          % (rep["output_triangles"], rep["output_vertices"], rep["actual_ratio"],
             rep["method"], time.perf_counter() - t0))
    for key in ("area_source", "area_output", "open_edges", "nonmanifold_edges"):
        if key in rep:
            print("  %-18s %s" % (key, rep[key]))
    for rec in rep["primitives"]:
        par = rec.get("cad_parameters") or {}
        print("  prim %-24s tris %6d angle %s fallback %s"
              % (str(rec.get("name"))[:24], rec.get("triangles", 0),
                 par.get("angle_deg"), rec.get("cad_fallback_reason")))


if __name__ == "__main__":
    main()
