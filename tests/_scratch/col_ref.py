"""Which iso curve's arc length does MoI divide the columns on?

    python tests/_scratch/col_ref.py [def] [angle] [face,face,...]

`parity.py` measures the V2 distance and `parity_uv.py` shows it is a column
placement difference, not points off the surface: on face 12 our columns sit at
u = k/8 +- 0.0005 while MoI's sit at 0.1294 / 0.2566 / 0.3826 / ... -- a spacing
that *shrinks* from 0.1294 to 0.1233 instead of staying flat.  A flat spacing is
what equal parameter steps give; a varying one is what equal *arc length* gives
on a sheet whose rows have different lengths.

Our `_grid_mesh` divides the u axis on the **middle** iso curve (v = 0.5).  This
probe asks whether MoI divides it on a boundary (v = 0 or v = 1) instead: for
each candidate row it computes the u values that cut that row into n equal arc
lengths and prints them next to MoI's measured values, in parameter units and in
millimetres of drift.

Nothing here changes the product.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.GCPnts import GCPnts_UniformAbscissa
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3
        else [12, 13, 14, 15])

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])


def moi_u(face_idx):
    """Distinct u parameters of MoI's vertices on that face (welded at 1e-4)."""
    surf = faces[face_idx][0]
    geom = surf.Surface().Surface()
    idx = np.where(owner == face_idx)[0]
    pts = np.unique(np.round(np.concatenate([V[f] for f in (F[i] for i in idx)]), 6), axis=0)
    us = []
    for q in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*q), geom)
        us.append(pr.LowerDistanceParameters()[0])
    us = np.sort(np.array(us))
    out = [[us[0]]]
    for t in us[1:]:
        if t - out[-1][-1] <= 1e-4:
            out[-1].append(t)
        else:
            out.append([t])
    return np.array([np.mean(c) for c in out])


print("%4s %5s %8s  %-48s %8s %8s"
      % ("face", "cols", "row", "u values (arc-length equal division)", "max du", "mm drift"))
for k in WANT:
    surf, bounds, rev, loops, sides = faces[k - 1]
    if not sides:
        print("%4d  not a grid face" % k)
        continue
    nu = sides[2]["cells"]
    ref = moi_u(k - 1)
    if len(ref) != nu + 1:
        print("%4d %5d %8s  MoI has %d columns, we have %d -- not comparable"
              % (k, nu, "", len(ref), nu))
        continue
    # mm per unit u, read at the middle of the face: the probe reports drift in
    # parameter units and in millimetres, and only the latter is comparable
    # between faces of different size.
    du = 1e-4
    mid = 0.5 * (bounds[0] + bounds[1])
    wmid = 0.5 * (bounds[2] + bounds[3])
    hi, lo = surf.Value(mid + du, wmid).Coord(), surf.Value(mid - du, wmid).Coord()
    tol = np.linalg.norm(np.array(hi) - np.array(lo)) / (2 * du)
    for w in (0.0, 0.25, 0.5, 0.75, 1.0):
        try:
            curve, a, b = C._iso(surf, bounds, 0, w)
            samp = GCPnts_UniformAbscissa(curve, nu + 1, a, b, 1e-7)
            if not samp.IsDone():
                continue
            us = np.array([samp.Parameter(i) for i in range(1, nu + 2)])
        except Exception as exc:  # a pole row has no iso curve worth sampling
            print("%4d %5d %8.2f  iso failed: %s" % (k, nu, w, exc))
            continue
        d = np.abs(us - ref)
        print("%4d %5d %8.2f  %-48s %8.5f %8.2f"
              % (k, nu, w,
                 " ".join("%.5f" % t for t in us), d.max(), d.max() * tol))
    print("%4d %5d %8s  %-48s" % (k, nu, "MOI",
                                  " ".join("%.5f" % t for t in ref)))
