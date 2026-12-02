"""Same facet-vs-corner-normal metric on MoI's own OBJ export (it keeps ngons)."""
import sys
import numpy as np
from pathlib import Path

path = Path(sys.argv[1])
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
# MoI writes (x, y, z) with the hull along y and up along -z.
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
N = np.stack([N[:, 0], -N[:, 2], N[:, 1]], axis=1)

ang, area, mid, sizes = [], [], [], []
for f in F:
    idx = [int(t[0]) - 1 for t in f]
    nb = [int(t[2]) - 1 if len(t) > 2 and t[2] else int(t[1]) - 1 for t in f]
    P = V[idx]
    # Newell normal of the polygon, then triangulate it for the area.
    n = np.zeros(3)
    for i in range(len(P)):
        a, b = P[i], P[(i + 1) % len(P)]
        n += np.cross(a, b)
    n /= max(np.linalg.norm(n), 1e-15)
    cn = N[nb].sum(0)
    cn /= max(np.linalg.norm(cn), 1e-15)
    a_ = 0.0
    for i in range(1, len(P) - 1):
        a_ += np.linalg.norm(np.cross(P[i] - P[0], P[i + 1] - P[0])) / 2
    ang.append(np.degrees(np.arccos(np.clip(abs(n @ cn), -1, 1))))
    area.append(a_)
    mid.append(P.mean(0))
    sizes.append(len(P))
ang = np.array(ang)
area = np.array(area)
mid = np.array(mid)
sizes = np.array(sizes)
print("polys %d  verts %d  total area %.2f m2  polys by size %s"
      % (len(F), len(V), area.sum(), {int(k): int(v) for k, v in zip(*np.unique(sizes, return_counts=True))}))
print("polygon facet-vs-corner angle: p50 %.1f p90 %.1f p99 %.1f max %.1f"
      % tuple(np.percentile(ang, [50, 90, 99, 100])))
for lo in (10, 20, 30, 45):
    m = ang > lo
    print("  >%2d deg: %4d polys  area %6.1f m2 (%.0f%%)"
          % (lo, m.sum(), area[m].sum(), 100 * area[m].sum() / area.sum()))
