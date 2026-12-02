"""Bind every MoI polygon to the CAD face it lies on, then report that face's own size.

    python tests/_scratch/moi_per_face.py [def]

Binding is by the polygon's worst vertex, not its centre: a big n-gon spanning a
curved panel has its centre well off the surface even when every vertex is on
it, and centre-distance puts those polygons on whatever plane happens to be
nearby (the deck), which reads as "MoI left the whole panel as one face" when it
did not.

The question this answers is whether MoI spaces its rows evenly across a face or
grades them: a paving mesh refines where the surface bends, a tensor grid does
not, and the difference shows up as a spread of polygon sizes inside one face.
"""
import json, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
import pathlib
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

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
worst_of = np.zeros(len(F))
for i, f in enumerate(F):
    P = V[f]
    best, where = 1e9, -1
    for k, surf in enumerate(surfs):
        d = gap(surf, P)
        if d < best:
            best, where = d, k
    if best < 0.5:
        owner[i], worst_of[i] = where, best
print("bound %d of %d polygons, worst vertex gap %.3f mm"
      % (int((owner >= 0).sum()), len(F), worst_of[owner >= 0].max() if (owner >= 0).any() else 0))


import json
cache = {}
for k in range(len(faces)):
    m = owner == k
    if m.any():
        cache[str(k + 1)] = int(m.sum())
pathlib.Path("tests/_scratch/_out/moi_face_counts.json").write_text(json.dumps(cache))
print("wrote", len(cache), "faces, polys", sum(cache.values()))
