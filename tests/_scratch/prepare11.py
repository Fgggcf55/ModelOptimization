"""Build the two GLBs the comparison render needs: source tessellation + paved."""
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
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    OUT.mkdir(parents=True, exist_ok=True)
    from forgebridge.cad_source import baseline
    from forgebridge.simplification import simplify_glb
    from forgebridge.surface_settings import surface_settings

    base = OUT / f"base{ident}.glb"
    var = OUT / f"var{ident}_ngons.glb"
    t0 = time.perf_counter()
    b = baseline(STORE / f"{ident}.xbf", base, None, lambda *a, **k: None)
    print("baseline %.1fs tris=%d verts=%d" % (time.perf_counter() - t0, b["triangles"], b["vertices"]))
    if var.exists():
        var.unlink()
    shutil.copyfile(base, var)
    t0 = time.perf_counter()
    simplify_glb(var, 1.0, lambda *a, **k: None, cad_surfaces=b["surfaces"],
                 default_policy=surface_settings(dict(ratio=1.0, mode="ngons")),
                 reference_span=1.0, cad_wiring=True)
    print("paved %.1fs" % (time.perf_counter() - t0))


if __name__ == "__main__":
    main()
