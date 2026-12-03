"""Measure the dihedral angle across the CAD edges two grid faces share.

The charter's first round: faces 23 and 26 share a CAD edge, and MoI lays no
vertex on it -- its polygons cross.  If the surfaces meet tangentially there,
MoI is meshing them as one domain, and our per-face tensor grid is the whole
explanation of 22 columns against 5.  If they meet at a real angle, cells cross
some other way and the next rounds go elsewhere.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from pathlib import Path

from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Vec
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
PAIRS = [(23, 26), (26, 27), (27, 28), (23, 27), (13, 18), (14, 19), (24, 25)]

doc, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def normal_at(surf, u, v):
    p, d1u, d1v = gp_Pnt(), gp_Vec(), gp_Vec()
    surf.D1(float(u), float(v), p, d1u, d1v)
    n = d1u.Crossed(d1v)
    m = n.Magnitude()
    if m < 1e-12:
        return None
    return np.array([n.X(), n.Y(), n.Z()]) / m


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
    if pr.NbPoints() == 0:
        return None
    return pr.LowerDistanceParameters()


print("faces    shared edges   verdict   worst    at")
for a, b in PAIRS:
    fa, fb = faces[a - 1], faces[b - 1]
    if not (isinstance(fa[0], BRepAdaptor_Surface) and isinstance(fb[0], BRepAdaptor_Surface)):
        print("%2d/%-2d   (not both curved)" % (a, b))
        continue
    ka = {k for loop in fa[3] for k, _ in loop}
    kb = {k for loop in fb[3] for k, _ in loop}
    shared = sorted(ka & kb)
    if not shared:
        print("%2d/%-2d   none" % (a, b))
        continue
    worst, where, seen = 0.0, "", 0
    for key in shared:
        pts = np.asarray(C._edge_samples(edges.FindKey(key), 9, None), dtype=float)
        for p in pts[1:-1]:
            ra, rb = uv_of(fa[0], p), uv_of(fb[0], p)
            if ra is None or rb is None:
                continue
            na, nb = normal_at(fa[0], *ra), normal_at(fb[0], *rb)
            if na is None or nb is None:
                continue
            seen += 1
            ang = float(np.degrees(np.arccos(np.clip(abs(float(na @ nb)), -1.0, 1.0))))
            if ang > worst:
                worst = ang
                where = "edge %d" % key
    if not seen:
        print("%2d/%-2d   %-12s  (no normal)" % (a, b, ",".join(map(str, shared))))
        continue
    verdict = "TANGENT" if worst < 2.0 else ("near" if worst < 10.0 else "angled")
    print("%2d/%-2d   edge %-9s  %-8s  %5.2f deg  %s"
          % (a, b, ",".join(str(k) for k in shared), verdict, worst, where))
