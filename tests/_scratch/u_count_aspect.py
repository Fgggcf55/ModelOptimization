"""Is the column count nu set by the face's aspect ratio?

    ./runtime/python.exe tests/_scratch/u_count_aspect.py [def]

Sections 147/153 hunted for "the base column count n" as an independent
parameter.  The per-polygon uv dump says something simpler: faces 11/13/14/17/
18/19/23 are all *strip* decompositions -- every MoI polygon spans the full v
range and the polygons tile the u range exactly.  So those faces are a 1 x nu
grid, nv = 1, and nu is just the polygon count.

That reframes the question.  If nv = 1 and nu > 1, the grid is not square, so
whatever picks nu must be looking at the face's shape.  IwSurfaceCache::
ComputeSizeTolerances (0x180498e7c) is the obvious source: it outputs

    param_5 = (d1/d3, d3/d1)     aspect ratio of the two edge pairs
    param_6 = (d1, d3)           the two edge lengths

and IwSurfaceTessDriver::TestAgainstTolerances (0x180541890:200-215) then uses
those to decide which direction to split: it compares the node's u and v
extents against the domain's, i.e. it splits the *longer* direction first.

This probe therefore measures, per face:
  * nv and nu from the shadow of the polygon uv rectangles,
  * the physical length of the u axis and of the v axis (arc length along the
    mid iso curve, so it is not fooled by a non-uniform parameterisation),
  * the ratio nu/nv against u_len/v_len.

If nu/nv tracks the length ratio, the column count is a "cells must not be
absurdly elongated" rule and can be implemented.  If it does not, nu comes from
somewhere else and the aspect idea is dead.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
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

N = 400


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    if not pr.NbPoints():
        return None
    return pr.LowerDistanceParameters()


def arc(surf, u0, u1, v0, v1):
    """arc length along the u axis (at v = (v0+v1)/2) and along v (at u mid)"""
    vm = 0.5 * (v0 + v1)
    um = 0.5 * (u0 + u1)
    ts = np.linspace(u0, u1, N + 1)
    pu = np.array([[surf.Value(t, vm).X(), surf.Value(t, vm).Y(), surf.Value(t, vm).Z()]
                   for t in ts])
    ts = np.linspace(v0, v1, N + 1)
    pv = np.array([[surf.Value(um, t).X(), surf.Value(um, t).Y(), surf.Value(um, t).Z()]
                   for t in ts])
    lu = float(np.linalg.norm(np.diff(pu, axis=0), axis=1).sum())
    lv = float(np.linalg.norm(np.diff(pv, axis=0), axis=1).sum())
    return lu, lv


print("face  polys  nv  nu   u_len    v_len    u/v     nu/nv   uv-domain")
for n in range(1, len(faces) + 1):
    surf, b, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    if not len(idx):
        continue
    u0, u1, v0, v1 = float(b[0]), float(b[1]), float(b[2]), float(b[3])
    su, sv = u1 - u0, v1 - v0
    if su <= 0 or sv <= 0:
        continue
    boxes = []
    for i in idx:
        vs = [uv_of(surf, V[j]) for j in F[i]]
        vs = [x for x in vs if x is not None]
        if not vs:
            continue
        boxes.append((min(x[0] for x in vs), max(x[0] for x in vs),
                      min(x[1] for x in vs), max(x[1] for x in vs)))
    if not boxes:
        continue
    nv = sum(1 for x in boxes if (x[3] - x[2]) > 0.9 * sv)
    nu = sum(1 for x in boxes if (x[1] - x[0]) > 0.9 * su)
    lu, lv = arc(surf, u0, u1, v0, v1)
    asp = lu / lv if lv > 1e-9 else 0.0
    print("%4d  %5d  %2d  %2d  %7.1f  %7.1f  %6.2f   %5.1f    u[%.3f,%.3f] v[%.3f,%.3f]%s"
          % (n, len(idx), nv, nu, lu, lv, asp, (nu / max(1, nv)),
             u0, u1, v0, v1, "  STRIP" if nv == 1 else ""))
