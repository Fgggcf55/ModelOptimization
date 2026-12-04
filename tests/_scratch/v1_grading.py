"""The structure of V1's column difference: rows, columns, and arc lengths.

    python tests/_scratch/v1_grading.py [def] [angle] [face,face,...]

V1 says "same vertex count"; when the counts differ the next question is what the
*shape* of the difference is.  For each face this prints

  * MoI's vertices split by row (v level) and their u columns;
  * the same for our grid;
  * each side's columns as **cumulative arc length along the row**, so a column
    set can be read as "equal arc" or "equal parameter" or "base + bisection"
    without assuming which.

A paving mesh refines where the surface bends, so its columns are a base grid
plus halves; a tensor grid's are uniform.  Printing the arc-length intervals and
their neighbour ratios is what separates the two.
"""
import json, sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = [int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3 else [11, 16, 14, 19]

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
           for k, n in counts.items()}

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])


def project(surf, pts):
    out = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]),
                                       surf.Surface().Surface())
        if not pr.NbPoints():
            out.append((np.nan, np.nan)); continue
        out.append(pr.LowerDistanceParameters())
    return np.array(out)


def arc_along(surf, bounds, axis, fraction, ts):
    """Cumulative arc length along the iso line at `fraction` of the other axis."""
    curve, a, b = C._iso(surf, bounds, axis, fraction)
    dense = np.linspace(a, b, 4001)
    pts = np.array([list(curve.Value(float(t)).Coord()) for t in dense])
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    return np.interp(np.clip(ts, a, b), dense, cum)


def report(surf, bounds, axis, row_v, us, tag):
    """Print one row's columns as u params and as arc length from the row's start."""
    us = np.sort(us)
    frac = (row_v - bounds[1]) / max(bounds[3] - bounds[1], 1e-12)
    L = arc_along(surf, bounds, axis, frac, us)
    d = np.diff(L)
    ratio = d[1:] / np.maximum(d[:-1], 1e-12)
    print("   %-4s row v=%.4f: %2d cols" % (tag, row_v, len(us)))
    print("        u   " + " ".join("%.5f" % x for x in us[:20]))
    print("        mm  " + " ".join("%.1f" % x for x in d[:20]))
    if len(ratio):
        print("        r   " + " ".join("%.2f" % x for x in ratio[:19]))


for k in WANT:
    surf, bounds, rev, loops, sides = faces[k - 1]
    print("face %d  bounds u %.4f..%.4f  v %.4f..%.4f"
          % (k, bounds[0], bounds[1], bounds[2], bounds[3]))
    # --- MoI: split by row ---------------------------------------------------
    idx = np.where(owner == k - 1)[0]
    pts = np.unique(np.round(np.concatenate([V[F[i]] for i in idx]), 6), axis=0)
    uv = project(surf, pts)
    ok = np.isfinite(uv[:, 0])
    uv = uv[ok]
    rows = np.round(uv[:, 1], 4)
    for r in np.unique(rows):
        sel = np.abs(rows - r) < 1e-4
        report(surf, bounds, 0, r, uv[sel, 0], "moi")
    # --- ours ----------------------------------------------------------------
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
    p = np.unique(np.round(np.asarray(p, float), 6), axis=0)
    uv2 = project(surf, p)
    uv2 = uv2[np.isfinite(uv2[:, 0])]
    rows2 = np.round(uv2[:, 1], 4)
    for r in np.unique(rows2):
        sel = np.abs(rows2 - r) < 1e-4
        report(surf, bounds, 0, r, uv2[sel, 0], "ours")
    print()
