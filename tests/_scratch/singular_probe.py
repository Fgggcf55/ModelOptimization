"""Scratch: def 11 里到底哪些面在 12° 下报 singular surface normal。

    python tests/_scratch/singular_probe.py 11
"""
import sys
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 11
    import shutil
    import tempfile
    import numpy as np
    from forgebridge.cad_workspace import part_variant
    from forgebridge import cad_cells as C

    real = C._surface_points
    hits = []

    def spy(surf, us, vs, reverse):
        try:
            return real(surf, us, vs, reverse)
        except C.UnsupportedSurface as exc:
            # Recompute to find the singular samples.
            p, du, dv = C.gp_Pnt(), C.gp_Vec(), C.gp_Vec()
            bad = []
            for u, v in zip(us, vs):
                surf.D1(float(u), float(v), p, du, dv)
                n = du.Crossed(dv).Coord()
                if np.linalg.norm(n) < 1e-14:
                    bad.append((float(u), float(v), p.Coord()))
            hits.append((str(surf.GetType()), len(us), len(bad), bad[:3]))
            raise

    C._surface_points = spy
    work = Path(tempfile.mkdtemp(prefix=f"sing{want}-"))
    shutil.copyfile(STORE / f"{want}.xbf", work / f"{want}.xbf")
    row = dict(definition=want, name="probe", color=None, reference_span=1.0)
    try:
        r = part_variant(work, row, dict(ratio=1.0, mode="ngons"),
                         dict(reused=0, computed=0, cad_definitions_read=[]))
        print("variant triangles", r.get("triangles"), "fallback", r.get("cad_fallback"))
    finally:
        C._surface_points = real
    print("faces that raised:", len(hits))
    for kind, n, bad, sample in hits:
        print(" ", kind, "points", n, "singular", bad, sample)


if __name__ == "__main__":
    main()
