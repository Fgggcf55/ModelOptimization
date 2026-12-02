"""Build Hull4's cells in process and report where the mesh is open and by how much."""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from collections import Counter
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
angle = float(sys.argv[1]) if len(sys.argv) > 1 else 12.0
doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (angle, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
print("estimate %d" % est)
allp, allt, base, owner = [], [], 0, []
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    try:
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    except Exception as exc:
        print("face %d failed: %s" % (i + 1, exc))
        continue
    allp.append(np.asarray(p, float)); allt.append(np.asarray(t) + base)
    owner += [i + 1] * len(t)
    base += len(p)
P = np.vstack(allp); T = np.vstack(allt)
# weld like the exporter does
key = np.round(P * 1e6).astype(np.int64)
_, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
inv = inv.ravel()
P = P[first]
T2 = inv[T]
print("verts %d tris %d" % (len(P), len(T2)))
c = Counter()
for a, b, d in T2:
    for e in ((a, b), (b, d), (d, a)):
        c[tuple(sorted(e))] += 1
print("edge uses %s" % dict(sorted(Counter(c.values()).items())))
open_e = np.array([e for e, n in c.items() if n == 1])
if len(open_e):
    L = np.linalg.norm(P[open_e[:, 0]] - P[open_e[:, 1]], axis=1)
    mid = (P[open_e[:, 0]] + P[open_e[:, 1]]) / 2
    print("open %d  length mm p50 %.3f max %.3f  total %.1f"
          % (len(open_e), np.percentile(L, 50), L.max(), L.sum()))
    # which face owns the triangle that uses each open edge, by nearest midpoint
    tri_mid = P[T2].mean(1)
    for label_, mask in (("longer than 1 mm", L > 1.0), ("all", np.ones(len(L), bool))):
        sel = np.nonzero(mask)[0][:8]
        for k in sel:
            d = np.linalg.norm(tri_mid - mid[k], axis=1)
            near = np.argsort(d)[:3]
            print("  %-16s len %7.3f at %s  faces %s" % (
                label_, L[k], np.round(mid[k], 2),
                sorted({owner[j] for j in near})))
