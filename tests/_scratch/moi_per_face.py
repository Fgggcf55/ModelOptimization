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
import json, os, sys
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
# A second slider stop brings a second export, and its polygons are numbered
# independently -- reusing the 12-degree cache would grade them against the
# wrong faces.  Defaults keep the 12-degree run exactly as it was.
MOI_OBJ = os.environ.get("FB_MOI_OBJ", "D:/moi_capture/_oracle/hull4_moi.obj")
ANGLE = float(os.environ.get("FB_ANGLE", "12.0"))
_stem = Path(MOI_OBJ).stem
OWNER_OUT = os.environ.get(
    "FB_MOI_OWNER",
    "tests/_scratch/_out/moi_owner.json" if _stem == "hull4_moi"
    else "tests/_scratch/_out/moi_owner_%s.json" % _stem)
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})

V, F = [], []
for line in open(MOI_OBJ):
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

print("%4s %-6s %6s %8s %7s %7s %7s %7s %8s"
      % ("face", "kind", "polys", "area", "minSide", "medSide", "size5", "size95", "ourArea"))
rows = []
for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    m = owner == k
    if not m.any():
        continue
    sizes, areas = [], []
    for i in np.where(m)[0]:
        P = V[F[i]]
        a = 0.0
        for j in range(1, len(P) - 1):
            a += np.linalg.norm(np.cross(P[j] - P[0], P[j + 1] - P[0])) / 2
        areas.append(a)
        sizes.append(np.sqrt(a))
    areas = np.array(areas); sizes = np.array(sizes)
    if sides:
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        kind = "trim"
    else:
        kind = "plane"
    rows.append((k + 1, kind, len(areas), areas.sum(), areas.min(), np.median(areas), sizes))
Path(OWNER_OUT).write_text(
    json.dumps({"owner": owner.tolist()}))

# Cache per-face count *and* area: the cell count alone says nothing about how
# big the cells are, and the size is what a viewer notices.  Named after the
# export for the same reason the owner cache is -- a 30-degree run must not
# overwrite the 12-degree stats.
import json
_stats = ("tests/_scratch/_out/moi_face_stats.json" if _stem == "hull4_moi"
          else "tests/_scratch/_out/moi_face_stats_%s.json" % _stem)
Path(_stats).write_text(
    json.dumps({str(r[0]): {"n": int(r[2]), "area": float(r[3])} for r in rows}))
print("owner cache -> %s" % OWNER_OUT)
print("face stats  -> %s" % _stats)

for r in rows:
    s = r[6]
    print("%4d %-6s %6d %8.2f %7.0f %7.0f %7.0f %7.0f %8s"
          % (r[0], r[1], r[2], r[3], s.min(), np.median(s), np.percentile(s, 5),
             np.percentile(s, 95), ""))
