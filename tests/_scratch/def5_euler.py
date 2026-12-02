"""Which runs carry the residue?  Per-face V-E+F on the paved mesh.

    python tests/_scratch/def5_euler.py 5
"""
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def stats(p, t):
    _, ids = np.unique(np.round(np.asarray(p, float) * 1e7).astype(np.int64), axis=0,
                       return_inverse=True)
    faces = ids[t]
    used = np.unique(faces)
    edges = np.vstack((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
    keys, counts = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    return len(used), len(keys), len(faces), counts


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1])
    grab = {}

    def fake(source, triangles, p, t, angle=12.0):
        grab.update(src=np.asarray(source, float), st=np.asarray(triangles),
                    p=np.asarray(p, float).copy(), t=np.asarray(t).copy())
        return True, ""

    real = cad_cells._connectivity_agrees
    real_tess = cad_cells.tessellate

    def tess(*a, **k):
        out = real_tess(*a, **k)
        grab["runs"] = out[3]["cad_runs"]
        return out

    cad_cells._connectivity_agrees = fake
    cad_cells.tessellate = tess
    try:
        from forgebridge.cad_workspace import part_variant
        work = Path(tempfile.mkdtemp(prefix=f"e{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._connectivity_agrees = real
        cad_cells.tessellate = real_tess

    p, t = grab["p"], grab["t"]
    v, e, f, counts = stats(p, t)
    print("whole: v%d e%d f%d euler %d nonmanifold %d" % (
        v, e, f, v - e + f, int((counts > 2).sum())))
    vs, es, fs, cs = stats(grab["src"], grab["st"])
    print("source: v%d e%d f%d euler %d nonmanifold %d" % (
        vs, es, fs, vs - es + fs, int((cs > 2).sum())))
    owner = []
    for k, run in enumerate(grab["runs"]):
        owner.append(np.full(int(run[1]), k))
    owner = np.concatenate(owner)
    print("runs %d, triangles %d" % (len(grab["runs"]), len(owner)))
    rows = []
    for k, run in enumerate(grab["runs"]):
        sel = owner == k
        if not sel.any():
            continue
        sub = np.asarray(p, float)[t[sel]].reshape(-1, 3)
        # weld inside the patch only
        _, ids = np.unique(np.round(sub * 1e7).astype(np.int64), axis=0,
                           return_inverse=True)
        fk = ids.reshape(-1, 3)
        uu = np.unique(fk)
        ee = np.unique(np.sort(np.vstack((fk[:, [0, 1]], fk[:, [1, 2]], fk[:, [2, 0]])),
                              axis=1), axis=0)
        rows.append((len(uu) - len(ee) + len(fk), k, run[0], len(fk)))
    rows.sort()
    print("most negative:")
    for r in rows[:6]:
        print("   euler %5d  run %4d %-11s %6d tri" % r)
    print("most positive:")
    for r in rows[-8:]:
        print("   euler %5d  run %4d %-11s %6d tri" % r)
    print("sum of per-run euler %d (whole %d)" % (sum(r[0] for r in rows), v - e + f))
    return 0


if __name__ == "__main__":
    sys.exit(main())
