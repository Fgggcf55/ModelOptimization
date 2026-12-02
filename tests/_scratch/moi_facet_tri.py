"""MoI's deviaton measured the way ours is: one triangle at a time.

moi_facet.py compares each n-gon's Newell normal with its corner normals, which
flatters a regular polygon -- a hexagon on a cylinder is planar to within a
degree while the four triangles it turns into are not.  A GLB cannot carry an
n-gon, so the honest comparison fans each polygon into triangles and measures
those against the same corner normals.

    python tests/_scratch/moi_facet_tri.py [path.obj]
"""
import sys
import numpy as np
from pathlib import Path

path = Path(sys.argv[1] if len(sys.argv) > 1 else "D:/moi_capture/_oracle/hull4_moi.obj")
V, N, F = [], [], []
for line in open(path, encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("vn "):
        N.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([tuple(t.split("/")) for t in line.split()[1:]])
V = np.array(V) / 1000.0
N = np.array(N)
N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-15)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
N = np.stack([N[:, 0], -N[:, 2], N[:, 1]], axis=1)

T, NC = [], []
for f in F:
    idx = [int(t[0]) - 1 for t in f]
    nrm = [int(t[2]) - 1 if len(t) > 2 and t[2] else int(t[1]) - 1 for t in f]
    for k in range(1, len(idx) - 1):
        T.append((idx[0], idx[k], idx[k + 1]))
        NC.append((nrm[0], nrm[k], nrm[k + 1]))
T = np.array(T); NC = np.array(NC)

A = V[T]
fn = np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0])
area = np.linalg.norm(fn, axis=1) / 2
fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-15)
cn = N[NC].sum(1)
cn /= np.maximum(np.linalg.norm(cn, axis=1, keepdims=True), 1e-15)
ang = np.degrees(np.arccos(np.clip(np.abs((fn * cn).sum(1)), -1, 1)))

print("triangles %d  area %.2f m2" % (len(T), area.sum()))
print("triangle facet-vs-corner angle: p50 %.1f p90 %.1f p99 %.1f max %.1f"
      % tuple(np.percentile(ang, [50, 90, 99, 100])))
for lo in (10, 20, 30, 45):
    m = ang > lo
    print("  >%2d deg: %4d tris  area %6.2f m2 (%.1f%%)"
          % (lo, m.sum(), area[m].sum(), 100 * area[m].sum() / area.sum()))
