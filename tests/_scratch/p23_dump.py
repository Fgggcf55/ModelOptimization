"""Dump face 23's MoI n-gon corners in (u,v).

Why: 127.2/126.4 fitted the 15 cells to a 43.87-unit dyadic lattice, but a binary
k-d tree rooted at the whole face can only give 2^m columns, and 15 is not 2^m.
Before guessing again, print what the cells actually are: corner count, u extent,
v extent, and whether the u boundaries repeat across the two long edges.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = int(sys.argv[2]) if len(sys.argv) > 2 else 23
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
idx = WANT - 1
surf = faces[idx][0]
S = surf.Surface().Surface() if hasattr(surf, "Surface") else surf

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def uv(p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), S)
    if not pr.NbPoints():
        return None
    a, b = pr.LowerDistanceParameters()
    return float(a), float(b)


def gap(pts):
    w = 0.0
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), S)
        if not pr.NbPoints():
            return 1e9
        w = max(w, pr.LowerDistance())
    return w


mine = [(i, f) for i, f in enumerate(F) if gap(V[f]) < 0.5]
print("face %d: %d polygons bound" % (WANT, len(mine)))
rows = []
for i, f in mine:
    pts = [uv(V[k]) for k in f]
    us = [p[0] for p in pts]; vs = [p[1] for p in pts]
    rows.append((min(us), max(us), min(vs), max(vs), len(f), i))
rows.sort()
for r in rows:
    print("u[%.5f,%.5f] v[%.5f,%.5f] n=%2d  du=%.5f dv=%.5f" % (r[0], r[1], r[2], r[3], r[4], r[1]-r[0], r[3]-r[2]))
us = sorted(set(round(r[0], 5) for r in rows) | set(round(r[1], 5) for r in rows))
print("distinct u bounds: %d" % len(us))
print([round(x, 5) for x in us])
