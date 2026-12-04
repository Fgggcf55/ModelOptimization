"""What UV grid does MoI actually lay on a face?

The per-face table (`moi_per_face.py`) says how many polygons MoI puts on a face
but not how they are arranged: fifteen polygons can be a 1x15 strip or a 3x5
patch, and those two readings call for different fixes.  This probe projects
every MoI vertex of a face onto that face's own surface, then prints the distinct
U and V values and the polygon size in each direction.

    python tests/_scratch/moi_uv_grid.py [def] [face ...]
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(a) for a in sys.argv[2:]]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.stack([np.array(V)[:, 0], -np.array(V)[:, 2], np.array(V)[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])


def uv_of(surf, pts):
    if isinstance(surf, BRepAdaptor_Surface):
        plane = surf.Surface().Surface()
    else:
        plane = surf
    out = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), plane)
        if not pr.NbPoints():
            return None
        u, v = pr.LowerDistanceParameters()
        out.append((u, v))
    return np.array(out)


def cluster(values, tol):
    values = np.sort(values)
    groups = [[values[0]]]
    for x in values[1:]:
        if x - groups[-1][-1] <= tol:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [float(np.mean(g)) for g in groups]


for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    face = k + 1
    if WANT and face not in WANT:
        continue
    m = owner == k
    if not m.any():
        continue
    span_u = bounds[1] - bounds[0]
    span_v = bounds[3] - bounds[2]
    us, vs, sizes = [], [], []
    for i in np.where(m)[0]:
        uv = uv_of(surf, V[F[i]])
        if uv is None:
            continue
        us.extend(uv[:, 0])
        vs.extend(uv[:, 1])
        sizes.append((np.ptp(uv[:, 0]) / max(span_u, 1e-12),
                      np.ptp(uv[:, 1]) / max(span_v, 1e-12)))
    us = np.array(us)
    vs = np.array(vs)
    cu = cluster(us, span_u * 1e-3)
    cv = cluster(vs, span_v * 1e-3)
    ours = ("%dx%d" % (sides[2]["cells"], sides[0]["cells"])) if sides else (
        "trim" if sides is None else "plane")
    print("face %2d  polys=%2d  ours=%s  distU=%2d distV=%2d"
          % (face, int(m.sum()), ours, len(cu), len(cv)))
    if len(cu) <= 40:
        print("   u %.4f..%.4f  n=%d  steps(rel) %s"
              % (cu[0], cu[-1], len(cu),
                 " ".join("%.3f" % (d / span_u) for d in np.diff(cu))))
    if len(cv) <= 40:
        print("   v %.4f..%.4f  n=%d  steps(rel) %s"
              % (cv[0], cv[-1], len(cv),
                 " ".join("%.3f" % (d / span_v) for d in np.diff(cv))))
    frac_u = np.array([s[0] for s in sizes])
    frac_v = np.array([s[1] for s in sizes])
    print("   poly spans: u %.3f/%.3f  v %.3f/%.3f (min/median)"
          % (frac_u.min(), np.median(frac_u), frac_v.min(), np.median(frac_v)))
