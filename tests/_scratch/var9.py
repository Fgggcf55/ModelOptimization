"""Build Hull4 (def 9) at a given surface angle and leave it in ``_out/``.

Same wiring as ``ours9.py`` but the angle comes from the command line and the
result is written as ``var9_ngons.glb`` so ``fig3way.py`` / ``caption3way.py``
can render the three-way sheet against MoI's own 12 deg export.

    python tests/_scratch/var9.py [angle] [name]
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
    ident = 9
    angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
    name = sys.argv[2] if len(sys.argv) > 2 else "var9_ngons"
    OUT.mkdir(parents=True, exist_ok=True)
    from forgebridge.cad_source import baseline
    from forgebridge.simplification import simplify_glb
    from forgebridge.surface_settings import surface_settings

    base = OUT / "base9.glb"
    b = baseline(STORE / ("%d.xbf" % ident), base, None, lambda *a, **k: None)
    surfaces = b["surfaces"]
    print("source tris=%d verts=%d area=%.4f"
          % (b["triangles"], b["vertices"], b.get("area", 0.0)))
    work = OUT / (name + ".glb")
    if work.exists():
        work.unlink()
    shutil.copyfile(base, work)
    t0 = time.perf_counter()
    rep = simplify_glb(
        work, 1.0, lambda *a, **k: None,
        cad_surfaces=surfaces,
        default_policy=surface_settings(
            dict(ratio=1.0, mode="ngons", angle_deg=angle, rough_deg=35.0)
        ),
        reference_span=1.0, cad_wiring=True,
    )
    print("angle %.1f  tris %d verts %d area %.4f method %s (%.1fs)"
          % (angle, rep["output_triangles"], rep["output_vertices"],
             rep.get("area_output", 0.0), rep["method"], time.perf_counter() - t0))
    for key in ("area_source", "area_output", "open_edges", "nonmanifold_edges"):
        if key in rep:
            print("  %-18s %s" % (key, rep[key]))


if __name__ == "__main__":
    main()
