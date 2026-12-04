"""What does each plate face cost per column?  A curve, not an endpoint.

Section 157 measured two endpoints: 22 columns everywhere keeps the part's max
at 16.632, and MoI's 15/15/13/13 pushes it to 26.509.  But the per-face table
there already shows the faces do not share the cost: 26/28 read 10.60 mm at 22
columns while 23/27 read 16.63, so 26/28 are carrying slack and 23/27 are the
ones setting the part-wide number.

This sweeps the column count on each plate face independently and reports that
face's own max, so the trade is a table instead of a choice between two
endpoints: which face can give back columns and still sit inside gate 6's
0.3 x 64.028 = 19.208 mm.

    python tests/_scratch/plate_cols.py [def] [angle] [lo] [hi]

Read-only; ``_grid_mesh`` is called directly and no product code is touched.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
LO = int(sys.argv[3]) if len(sys.argv) > 3 else 13
HI = int(sys.argv[4]) if len(sys.argv) > 4 else 22
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples0 = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
            for k, n in counts.items()}


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


def face_max(surf, bounds, rev, sides, samples):
    p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    p = np.asarray(p, float)
    A = p[np.asarray(t)]
    d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(A), -1)
    return float(d.max())


print("%4s %5s %5s %7s %7s %6s" % ("face", "u", "v", "tris", "max", "note"))
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    face = i + 1
    if face not in (23, 26, 27, 28):
        continue
    nv = sides[0]["cells"]
    keys = [entry["segs"][0][0] for entry in (sides[2], sides[3])]
    for nu in range(LO, HI + 1):
        s = {k: dict(v) for k, v in sides.items()}
        for side in (2, 3):
            s[side]["cells"] = nu
            s[side].pop("breaks", None)
        samples = dict(samples0)
        for key in keys:
            samples[key] = C._edge_samples(edges.FindKey(key), nu, None)
        m = face_max(surf, bounds, rev, s, samples)
        marker = ""
        if nu == HI:
            marker = "current"
        if m <= 19.208:
            marker = (marker + " ok").strip()
        print("%4d %5d %5d %7d %7.3f %6s"
              % (face, nu, nv, 2 * nu * nv, m, marker))
