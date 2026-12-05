"""Does MoI subdivide a planar face at all?

    python tests/_scratch/plane_leaf.py [def] [face ...]

Face 20 is planar (gp_Pln) and MoI ships it as **one** polygon with 64 corners
while we ship 32 quads (64 triangles, 62 on MoI's side).  Round 47 explained
the 64 corners as merges of a paved grid; this probe asks the cheaper question
first: how many of those corners are collinear (i.e. boundary union points that
a root leaf would carry anyway), and how many are real cells?

If a plane's root node passes every gate -- sag 0, turn 0, area >> domain/1e4 --
then the tree stops at the root and one polygon is *exactly* what the rule
produces.  That is testable without any code assumption: count corners vs
collinear corners, and read how many distinct boundary points each loop has.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [20]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

# which faces are planes, and what MoI ships on them
print("%-5s %-12s %-7s %-9s %s" % ("face", "type", "MoI poly", "MoI tris", "our grid"))
for n, f in enumerate(faces, 1):
    surf = f[0]
    kind = "plane" if not isinstance(surf, BRepAdaptor_Surface) else str(surf.GetType()).replace("GeomAbs_", "")
    idx = np.where(owner == n - 1)[0]
    tris = sum(len(F[i]) - 2 for i in idx)
    grid = "" if not f[4] else "%dx%d" % (f[4][2]["cells"], f[4][0]["cells"])
    if kind == "plane" or n in WANT:
        print("%-5d %-12s %-7d %-9d %s" % (n, kind, len(idx), tris, grid))

TOL = float(sys.argv[0] and 5.0)


def uv_of(surf, p):
    pt = gp_Pnt(*[float(x) for x in p])
    if isinstance(surf, BRepAdaptor_Surface):
        pr = GeomAPI_ProjectPointOnSurf(pt, surf.Surface().Surface())
        if not pr.NbPoints():
            return None
        u, v = pr.LowerDistanceParameters()
        return np.array([u, v])
    return np.array(C._plane_uv(surf, [np.array(p)])[0])


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    print("=" * 72)
    print("face %d   MoI polygons %d" % (n, len(idx)))
    for i in idx:
        poly = F[i]
        uvs = [uv_of(surf, V[j]) for j in poly]
        uvs = [uv for uv in uvs if uv is not None]
        P = np.array(uvs)
        print("  poly %d  nv=%d" % (i, len(poly)))
        # collinear corners in 3D (T-vertices), measured on the shared polygon
        Q = V[poly]
        m = len(Q)
        flat = 0
        spans = []
        for k in range(m):
            a, b, c = Q[(k - 1) % m], Q[k], Q[(k + 1) % m]
            e0, e1 = a - b, c - b
            n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
            if n0 < 1e-9 or n1 < 1e-9:
                flat += 1
                continue
            ang = np.degrees(np.arccos(np.clip(e0.dot(e1) / (n0 * n1), -1, 1)))
            spans.append(n0)
            if abs(180.0 - ang) < TOL:
                flat += 1
        print("     corners %d   collinear(<%.0f deg) %d   real %d" % (m, TOL, flat, m - flat))
        print("     edge lengths mm: min %.3f  p50 %.3f  max %.3f" % (
            min(spans), np.median(spans), max(spans)))
    # our side
    if sides:
        print("  our grid %dx%d   our loops %d" % (sides[2]["cells"], sides[0]["cells"], len(loops)))
    # root node gates: a plane has zero sag and zero turn
    print("  root gates: sag 0 (plane)  turn 0 (plane)  area vs floor needs domain/1e4")
