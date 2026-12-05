"""How much of MoI's 1,530 triangles is T-vertex inflation?

    python tests/_scratch/tvertex.py [def]

The oracle OBJ is n-gons, and a face that shares an edge with a neighbour whose
grid is finer carries the neighbour's columns as *collinear* extra corners.  A
9-cell strip with three such points per edge triangulates to 43 triangles while
still being 9 cells (face 1/2 read exactly that: 9 polygons, 43 triangles, and
every polygon spans the full u with u in {0, 0.5, 1}).

V0 compares triangle counts, so those corners count as mesh density when they are
not: they are the neighbour's, already counted on the neighbour's face.  This
probe drops every corner whose interior angle is within TOL of 180 degrees and
prints the clean triangle count next to ours, per face.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
TOL = float(os.environ.get("TV_TOL", "5.0")) if False else 5.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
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
        if isinstance(surf, BRepAdaptor_Surface):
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


def clean_verts(P):
    """Drop corners whose turn is within TOL of straight (a T-vertex)."""
    n = len(P)
    keep = []
    for i in range(n):
        a, b, c = P[(i - 1) % n], P[i], P[(i + 1) % n]
        e0, e1 = a - b, c - b
        n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
        if n0 < 1e-12 or n1 < 1e-12:
            keep.append(True)
            continue
        ang = np.degrees(np.arccos(np.clip(e0 @ e1 / (n0 * n1), -1, 1)))
        keep.append(abs(ang - 180.0) > TOL)
    return np.array(keep)


print("%4s %6s %6s %6s %7s %6s %6s %7s"
      % ("face", "ours", "moi", "cells", "Tverts", "clean", "gap", "gapC"))
tot = np.zeros(4)
rows = []
for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    ours = len(t)
    idx = np.nonzero(owner == k)[0]
    moi = int(sum(len(F[i]) - 2 for i in idx))
    clean = 0
    tv = 0
    for i in idx:
        keep = clean_verts(V[F[i]])
        tv += int((~keep).sum())
        m = int(keep.sum())
        clean += max(m - 2, 1)
    tot += [ours, moi, tv, clean]
    rows.append((clean - ours, k + 1, ours, moi, len(idx), tv, clean))
    print("%4d %6d %6d %6d %7d %6d %+7d %+6d"
          % (k + 1, ours, moi, len(idx), tv, clean, ours - moi, ours - clean))
print("%-6s %6d %6d %6d %7d %6d %+7d %+6d"
      % ("total", tot[0], tot[1], 0, tot[2], tot[3], tot[0] - tot[1], tot[0] - tot[3]))
print()
print("worst |clean gap| first:")
for d, k, o, mo, pl, tv, cl in sorted(rows, key=lambda r: -abs(r[0]))[:8]:
    print("  face %2d ours %4d moi %4d (clean %4d, T %3d)  gap %+4d"
          % (k, o, mo, cl, tv, d))
