"""Vertex-set agreement per face, without requiring equal vertex counts.

    python tests/_scratch/node_share.py [def] [angle]

``parity.py`` can only score a face when both sides have the same vertex count,
which leaves 27 of 31 faces unscored -- including 24/25, the two biggest.  Cell
counts are 742 against 481, but section 160 showed the triangle counts are
already 0.954x, so the open question is whether the *packing* differs or only
the bookkeeping (quads against n-gons).

This probe answers that directly: weld each side at 0.05 mm and, for every
vertex on one side, report the distance to the nearest vertex on the other.
A face whose packing matches shows p90 near 0 and a small max; a face that is
packed differently shows both large regardless of counts.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WELD = 0.05
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
surfs = [f[0] for f in faces]


def gap(surf, pts):
    worst = 0.0
    for p in pts:
        if hasattr(surf, "Surface"):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            if not pr.NbPoints():
                return 1e9
            d = pr.LowerDistance()
        else:
            d = abs(surf.Distance(gp_Pnt(*p)))
        worst = max(worst, d)
    return worst


owner = np.full(len(F), -1)
for i, f in enumerate(F):
    P = V[f]
    best, where = 1e9, -1
    for k, surf in enumerate(surfs):
        d = gap(surf, P)
        if d < best:
            best, where = d, k
    if best < 0.5:
        owner[i] = where


def weld(P):
    keep = []
    for p in P:
        if not keep or np.min(np.linalg.norm(np.asarray(keep) - p, axis=1)) > WELD:
            keep.append(p)
    return np.asarray(keep)


def near(a, b):
    if not len(a) or not len(b):
        return np.full(len(a), 1e9)
    out = np.empty(len(a))
    for i in range(0, len(a), 256):
        blk = a[i:i + 256]
        out[i:i + 256] = np.min(np.linalg.norm(blk[:, None, :] - b[None, :, :], axis=2), axis=1)
    return out


print("%4s %-6s %5s %5s %7s %7s %8s  %s"
      % ("face", "kind", "ours", "moi", "p90", "max", "<=0.05", "verdict"))
allA, allB = [], []
rows = []
for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind = "plane"
    idx = np.nonzero(owner == k)[0]
    P = V[np.unique(np.concatenate([F[i] for i in idx]))] if len(idx) else np.zeros((0, 3))
    a, b = weld(p), weld(P)
    if not len(b):
        continue
    d = near(a, b)
    share = float((d <= WELD).mean())
    verdict = "same" if (share > 0.9 and d.max() < 0.5) else ("near" if share > 0.6 else "other")
    rows.append((share, k + 1, kind, len(a), len(b), d, verdict))
    allA.append(d)
    print("%4d %-6s %5d %5d %7.3f %7.3f %8.2f  %s"
          % (k + 1, kind, len(a), len(b), np.percentile(d, 90), d.max(), share, verdict))
d = np.concatenate(allA)
print("%-13s %5s %5s %7.3f %7.3f %8.2f"
      % ("all 31", "", "", np.percentile(d, 90), d.max(), float((d <= WELD).mean())))
print()
print("worst share first:")
for share, k, kind, na, nb, dd, verdict in sorted(rows)[:8]:
    print("  face %2d %-6s ours %4d moi %4d  p90 %6.2f max %6.2f  share %.2f  %s"
          % (k, kind, na, nb, np.percentile(dd, 90), dd.max(), share, verdict))
