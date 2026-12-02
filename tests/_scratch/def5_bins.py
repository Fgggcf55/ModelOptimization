"""Where does def 5's paved area come from?  Bin by box and by run kind.

    python tests/_scratch/def5_bins.py [def] [bins] [i j k ...]

Runs the archived .xbf through the CAD cell path with the connectivity gate
short-circuited (so the 12 degree pass is kept instead of being retried), then
reports, for the worst bins, how much area each run kind contributes and what
the source has in the same box.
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


def area_of(p, t):
    c = np.asarray(p, dtype=float)[np.asarray(t)]
    n = np.cross(c[:, 1] - c[:, 0], c[:, 2] - c[:, 0])
    return 0.5 * np.linalg.norm(n, axis=1), c.mean(axis=1)


NAMES = ["grid", "trim", "plane_cells", "plane", "pole"]


def run_kinds(result):
    """One run kind per triangle, in the order the triangles are stored."""
    out = []
    for run in result["cad_runs"]:
        out.append(np.full(int(run[1]), NAMES.index(run[0]), dtype=np.int64))
    return np.concatenate(out)


def main():
    from forgebridge import cad_cells

    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    bins = int(sys.argv[2]) if len(sys.argv) > 2 else 16
    grab, holder = {}, {}

    def fake(source, triangles, p, t, angle=12.0):
        grab.update(src=np.asarray(source, float), st=np.asarray(triangles),
                    p=np.asarray(p, float).copy(), t=np.asarray(t).copy())
        return True, ""

    real = cad_cells._connectivity_agrees
    real_tess = cad_cells.tessellate

    def tess(*a, **k):
        out = real_tess(*a, **k)
        holder["cad_runs"] = out[3]["cad_runs"]
        return out

    cad_cells._connectivity_agrees = fake
    cad_cells.tessellate = tess
    try:
        from forgebridge.cad_workspace import part_variant

        work = Path(tempfile.mkdtemp(prefix=f"b{ident}-"))
        shutil.copyfile(STORE / f"{ident}.xbf", work / f"{ident}.xbf")
        part_variant(work, dict(definition=ident, name="d", color=None,
                                reference_span=1.0),
                     dict(ratio=1.0, mode="ngons"),
                     dict(reused=0, computed=0, cad_definitions_read=[]))
    finally:
        cad_cells._connectivity_agrees = real
        cad_cells.tessellate = real_tess

    p, t = grab["p"], grab["t"]
    a1, c1 = area_of(p, t)
    a2, c2 = area_of(grab["src"], grab["st"])
    kind = run_kinds(holder)
    lo = np.minimum(c1.min(0), c2.min(0))
    hi = np.maximum(c1.max(0), c2.max(0))
    size = (hi - lo) / bins

    def cell(c):
        return np.clip(((c - lo) / np.maximum(hi - lo, 1e-9) * bins).astype(int),
                       0, bins - 1)

    i1, i2 = cell(c1), cell(c2)
    flat1 = (i1[:, 0] * bins + i1[:, 1]) * bins + i1[:, 2]
    flat2 = (i2[:, 0] * bins + i2[:, 1]) * bins + i2[:, 2]
    A = np.zeros(bins ** 3)
    np.add.at(A, flat1, a1)
    B = np.zeros(bins ** 3)
    np.add.at(B, flat2, a2)
    d = A - B
    print("def %d  mine %.4f  theirs %.4f  diff %+.4f (%+.3f%%)  ratio %.5f  tris %d vs %d"
          % (ident, a1.sum(), a2.sum(), d.sum(), 100 * d.sum() / a2.sum(),
             a1.sum() / a2.sum(), len(t), len(grab["st"])))
    by = {}
    for k in np.unique(kind):
        by.setdefault(NAMES[k] if k < len(NAMES) else str(k), 0.0)
        by[NAMES[k] if k < len(NAMES) else str(k)] += float(a1[kind == k].sum())
    print("mine by run: %s" % {k: round(v, 4) for k, v in sorted(by.items())})

    order = np.argsort(-np.abs(d))
    print("worst bins:")
    for k in order[:8]:
        i, j, l = k // (bins * bins), (k // bins) % bins, k % bins
        org, sz = lo + np.array([i, j, l]) * size, size
        sel = flat1 == k
        mix = {}
        if sel.any():
            for kk, vv in zip(kind[sel], a1[sel]):
                mix[NAMES[kk] if kk < len(NAMES) else str(kk)] = round(
                    mix.get(NAMES[kk] if kk < len(NAMES) else str(kk), 0.0) + float(vv), 4)
        print("  bin (%2d,%2d,%2d) mine %8.4f (%4d tri) theirs %8.4f (%4d tri) d %+.4f  at %s"
              % (i, j, l, A[k], int(sel.sum()), B[k], int((flat2 == k).sum()), d[k],
                 np.array2string(org, precision=3), ))
        print("      size %s  mine: %s" % (np.array2string(sz, precision=4), mix))
    print("positive %.4f negative %.4f" % (d[d > 0].sum(), d[d < 0].sum()))

    want = [int(x) for x in sys.argv[3:]]
    if len(want) == 3:
        k = (want[0] * bins + want[1]) * bins + want[2]
        org = lo + np.array(want) * size
        hi2 = org + size
        sel = flat1 == k
        print("\n=== bin %s  [%s .. %s] ===" % (want, np.round(org, 4), np.round(hi2, 4)))
        idx = np.flatnonzero(sel)
        prints = 0
        for q in idx:
            if a1[q] < 0.002:
                continue
            prints += 1
            if prints > 25:
                break
            c = c1[q]
            n = np.cross(p[t[q]][1] - p[t[q]][0], p[t[q]][2] - p[t[q]][0])
            n = n / max(np.linalg.norm(n), 1e-30)
            print("  tri %6d %-11s a %.5f  n %s  p %s"
                  % (q, NAMES[kind[q]], a1[q], np.array2string(n, precision=3),
                     np.array2string(c, precision=4)))
        srcsel = flat2 == k
        print("  source in bin: %d triangles, %.4f m2" % (int(srcsel.sum()), B[k]))
        if srcsel.any():
            s = np.flatnonzero(srcsel)
            s = s[np.argsort(-a2[s])][:8]
            for q in s:
                c = c2[q]
                n = np.cross(grab["src"][grab["st"][q]][1] - grab["src"][grab["st"][q]][0],
                             grab["src"][grab["st"][q]][2] - grab["src"][grab["st"][q]][0])
                n = n / max(np.linalg.norm(n), 1e-30)
                print("  src tri %6d a %.5f  n %s  p %s"
                      % (q, a2[q], np.array2string(n, precision=3),
                         np.array2string(c, precision=4)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
