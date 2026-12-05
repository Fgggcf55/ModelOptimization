"""Per-face triangle ledger: ours vs MoI, in the units V0 actually compares.

    python tests/_scratch/v0_ledger.py [def]

MoI's OBJ carries n-gons (481 of them: 9 tris, 245 quads, ...), so its 1,530 is
the ear-clipped triangle count, not the face count.  A face-by-face comparison
that reads "polys" against "our tris" is therefore wrong by a factor of (n-2).
This probe triangulates both sides the same way and prints the residual.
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

print("%4s %-8s %6s %6s %7s %6s %6s"
      % ("face", "kind", "ours", "moi", "gap", "polys", "share"))
tot_o = tot_m = 0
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
    ours = len(t)
    m = owner == k
    moi = int(sum(len(F[i]) - 2 for i in np.nonzero(m)[0]))
    polys = int(m.sum())
    tot_o += ours
    tot_m += moi
    rows.append((ours - moi, k + 1, kind, ours, moi, polys))
    print("%4d %-8s %6d %6d %+7d %6d %6.2f"
          % (k + 1, kind, ours, moi, ours - moi, polys, moi / max(tot_m, 1)))
print("%-14s %6d %6d %+7d" % ("total", tot_o, tot_m, tot_o - tot_m))
print()
print("worst residual first:")
for d, k, kind, o, mo, pl in sorted(rows, reverse=True)[:8]:
    print("  face %2d %-8s ours %4d moi %4d  %+5d  polys %d" % (k, kind, o, mo, d, pl))
