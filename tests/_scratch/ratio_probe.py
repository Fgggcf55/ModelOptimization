"""Does a smaller retention ratio really give more triangles?  Reproduce on def 9."""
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
    ratios = [float(x) for x in sys.argv[2:]] or [0.01, 0.02, 0.05, 0.2]
    OUT.mkdir(parents=True, exist_ok=True)
    from forgebridge.cad_source import baseline
    from forgebridge.simplification import simplify_glb
    from forgebridge.surface_settings import surface_settings

    base = OUT / f"ratio_base{ident}.glb"
    b = baseline(STORE / f"{ident}.xbf", base, None, lambda *a, **k: None)
    print("source tris=%d verts=%d" % (b["triangles"], b["vertices"]))
    for ratio in ratios:
        work = OUT / f"ratio_{ident}_{ratio:.2f}.glb"
        if work.exists():
            work.unlink()
        shutil.copyfile(base, work)
        t0 = time.perf_counter()
        rep = simplify_glb(work, ratio, lambda *a, **k: None, cad_surfaces=b["surfaces"],
                           default_policy=surface_settings(dict(ratio=ratio, mode="ngons")),
                           reference_span=1.0, cad_wiring=True)
        print("ratio %.2f -> tris %6d verts %6d actual %.3f method %s (%.1fs)"
              % (ratio, rep["output_triangles"], rep["output_vertices"],
                 rep["actual_ratio"], rep["method"], time.perf_counter() - t0))
        for rec in rep["primitives"]:
            par = rec.get("cad_parameters") or {}
            print("    prim angle %s fallback %s floor %s"
                  % (par.get("angle_deg"), rec.get("cad_fallback_reason"),
                     par.get("target_unreachable")))


if __name__ == "__main__":
    main()
