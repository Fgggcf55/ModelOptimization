"""def 5: the six trim faces that emit 10.9k mm2 inside a tiny box -- where is the
area coming from?

    python tests/_scratch/def5_long.py 5 [call ...]

Wraps ``_trim_mesh`` and, for every call, reports the longest triangle edge, how
many triangles exceed the bbox diagonal, and the uv ring extent.  Sorted by the
emitted area.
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


def tri_area(p, t):
    c = np.asarray(p, dtype=float)[np.asarray(t)]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    return 0.5 * np.linalg.norm(n, axis=1)


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    wanted = set(int(x) for x in sys.argv[2:] if not x.startswith("-")) if len(sys.argv) > 2 else None
    calls = []
    real = cad_cells._trim_mesh

    def wrap(surf, bounds, reverse, loops, samples):
        p, t, n = real(surf, bounds, reverse, loops, samples)
        a1 = tri_area(p, t)
        lo = np.min(np.asarray(p, float), axis=0)
        hi = np.max(np.asarray(p, float), axis=0)
        diag = float(np.linalg.norm(hi - lo))
        tri = np.asarray(t)
        e = np.stack([
            np.linalg.norm(np.asarray(p, float)[tri[:, 0]] - np.asarray(p, float)[tri[:, 1]], axis=1),
            np.linalg.norm(np.asarray(p, float)[tri[:, 1]] - np.asarray(p, float)[tri[:, 2]], axis=1),
            np.linalg.norm(np.asarray(p, float)[tri[:, 2]] - np.asarray(p, float)[tri[:, 0]], axis=1),
        ], axis=1)
        chains = []
        for loop in loops:
            pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
            chains.append(np.vstack([q if not i else q[1:] for i, q in enumerate(pieces)]))
        rings = [np.asarray(r, float) for r in cad_cells._surface_uv(surf, bounds, chains)]
        flat = np.vstack(rings)
        calls.append(dict(
            ntri=len(t), area=float(a1.sum()), lo=lo, hi=hi, diag=diag,
            worst=float(e.max()), nlong=int((e > max(diag, 1e-9)).any(axis=1).sum()),
            uv=[float(x) for x in np.ptp(flat, axis=0)],
            rings=len(rings), bpts=len(flat), bounds=[float(x) for x in np.ravel(bounds)],
            type=type(surf).__name__, centre=((a1[:, None] * np.asarray(p, float)[tri].mean(1)).sum(0) / max(a1.sum(), 1e-30)),
            p=np.asarray(p, float), t=tri, uv_flat=flat,
        ))
        return p, t, n

    cad_cells._trim_mesh = wrap
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"L{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None, reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._trim_mesh = real

    print("%-5s %6s %10s %8s %8s %8s %6s %6s %-22s %s" %
          ("#", "tris", "area", "diag", "longest", "n>diag", "rings", "bpts", "centre", "uv span"))
    order = sorted(range(len(calls)), key=lambda i: -calls[i]["area"])[:12]
    for i in order:
        c = calls[i]
        print("%-5d %6d %10.1f %8.2f %8.2f %8d %6d %6d %-22s %s" % (
            i, c["ntri"], c["area"], c["diag"], c["worst"], c["nlong"], c["rings"],
            c["bpts"], np.array2string(c["centre"], precision=1),
            np.round(c["uv"], 4).tolist()))
    print("\nuv span / bounds / bbox of the six 10.9k faces:")
    for i, c in enumerate(calls):
        if c["area"] < 10000.0 or c["area"] > 12000.0:
            continue
        if wanted is not None and i not in wanted:
            continue
        print("  #%-4d tris %5d area %9.1f  bbox %s .. %s" % (
            i, c["ntri"], c["area"],
            np.array2string(c["lo"], precision=2), np.array2string(c["hi"], precision=2)))
        print("        bounds %s  uv span %s  rings %d bpts %d" % (
            np.round(c["bounds"], 6).tolist(), np.round(c["uv"], 5).tolist(),
            c["rings"], c["bpts"]))
        tri = c["t"]
        p = c["p"]
        e = np.stack([
            np.linalg.norm(p[tri[:, 0]] - p[tri[:, 1]], axis=1),
            np.linalg.norm(p[tri[:, 1]] - p[tri[:, 2]], axis=1),
            np.linalg.norm(p[tri[:, 2]] - p[tri[:, 0]], axis=1),
        ], axis=1)
        a1 = tri_area(p, tri)
        q = np.argsort(-a1)[:4]
        for j in q:
            print("        tri %5d area %9.2f edges %s  verts %s" % (
                j, a1[j], np.round(e[j], 2).tolist(),
                np.array2string(p[tri[j]], precision=1).replace("\n", "")))


if __name__ == "__main__":
    main()
