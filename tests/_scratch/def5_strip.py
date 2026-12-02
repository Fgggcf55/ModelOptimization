"""Face 39: how many strips does the trim cut it into, and what does each emit?

    python tests/_scratch/def5_strip.py 5 39
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def ring_area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def main():
    from forgebridge import cad_cells

    ident, target = int(sys.argv[1]), int(sys.argv[2])
    log = {"face": 0, "idx": 0, "pieces": []}
    real_domain = cad_cells._trim_domain
    real_trim = cad_cells._trim_mesh

    def domain(rings):
        uv, tri = real_domain(rings)
        log["pieces"].append(dict(rings=[np.asarray(r)[[0, -1]] for r in rings],
                                  ntri=len(tri),
                                  area=sum(ring_area(np.asarray(r)) for r in rings),
                                  uv_lo=np.vstack([np.asarray(r) for r in rings]).min(0),
                                  uv_hi=np.vstack([np.asarray(r) for r in rings]).max(0)))
        return uv, tri

    def trim(surf, bounds, reverse, loops, samples):
        mine = len(log["pieces"])
        out = real_trim(surf, bounds, reverse, loops, samples)
        if log["idx"] == target:
            p, t, _ = out
            c = p[t]
            a = 0.5 * np.linalg.norm(np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0]), axis=1)
            box = np.vstack([np.asarray(samples[k]) for loop in loops for k, _ in loop])
            print("face %d: %d strips, %d tris, %.1f mm2, boundary box %s .. %s" % (
                target, len(log["pieces"]) - mine, len(t), a.sum(),
                np.round(box.min(0), 2), np.round(box.max(0), 2)))
            for i, piece in enumerate(log["pieces"][mine:]):
                print("   strip %2d: %d tris, uv area %7.5f, uv box %s .. %s" % (
                    i, piece["ntri"], piece["area"], np.round(piece["uv_lo"], 4),
                    np.round(piece["uv_hi"], 4)))
        return out

    others = {}
    for name in ("_grid_mesh", "_plane_mesh"):
        real = getattr(cad_cells, name)

        def make(real):
            def wrap(*a, **k):
                log["idx"] += 1
                return real(*a, **k)
            return wrap

        others[name] = real
        setattr(cad_cells, name, make(real))

    def trim2(*a, **k):
        log["idx"] += 1
        return trim(*a, **k)

    cad_cells._trim_domain = domain
    cad_cells._trim_mesh = trim2
    try:
        from forgebridge.cad_workspace import part_variant
        import shutil
        import tempfile
        work = Path(tempfile.mkdtemp(prefix=f"s{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        cad_cells._connectivity_agrees = lambda *a, **k: (True, "")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._trim_domain = real_domain
        cad_cells._trim_mesh = real_trim
        for name, real in others.items():
            setattr(cad_cells, name, real)
    return 0


if __name__ == "__main__":
    sys.exit(main())
