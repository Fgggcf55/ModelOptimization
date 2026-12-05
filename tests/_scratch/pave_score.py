"""Score our grid's cell boundaries against MoI's, per axis.

    python tests/_scratch/pave_score.py [def] [face ...]

``node_share.py`` measures vertex overlap in 3 mm space, which breaks down on
curved faces: MoI reparametrises on import (section 162.3), so a column that is
the right cell boundary can still sit 1-8 mm from MoI's vertex on an 853 mm
leaf.  This probe scores the thing the paving rule actually decides -- the
boundary table per parameter axis -- with a tolerance proportional to the
axis span, and reports both directions:

  recall     of MoI's boundaries, how many we also have (we are missing cells)
  precision  of ours, how many MoI also has (we have cells MoI does not)

Both at TOL of the span, because the importer's drift is a fraction of the
span, not an absolute distance.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 24, 26]
import os
TOL = float(os.environ.get("PS_TOL", "0.005"))   # absolute, in parameter space
ANGLE = 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def uv(surf, pts):
    out = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
        out.append(pr.LowerDistanceParameters() if pr.NbPoints() else (np.nan, np.nan))
    return np.array(out)


def real_corners(P, tol=5.0):
    """Drop collinear corners -- a neighbour's union point, not this cell's."""
    m = len(P)
    keep = []
    for k in range(m):
        a, b, c = P[(k - 1) % m], P[k], P[(k + 1) % m]
        e0, e1 = a - b, c - b
        n0, n1 = np.linalg.norm(e0), np.linalg.norm(e1)
        if n0 < 1e-9 or n1 < 1e-9:
            continue
        ang = np.degrees(np.arccos(np.clip(e0.dot(e1) / (n0 * n1), -1, 1)))
        if abs(180.0 - ang) >= tol:
            keep.append(P[k])
    return np.array(keep) if keep else np.zeros((0, 3))


def dedupe(x, tol=1e-4):
    x = np.sort(np.asarray(x, dtype=float))
    x = x[np.isfinite(x)]
    keep = [x[0]] if len(x) else []
    for q in x[1:]:
        if q - keep[-1] > tol:
            keep.append(q)
    return np.array(keep)


print("%4s %-6s %3s %5s %5s %6s %6s %6s %6s"
      % ("face", "kind", "ax", "ours", "MoI", "recall", "precis", "tol", "mean d"))
for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    if sides:
        p, t, _ = C._grid_mesh(surf, bounds, rev, sides, samples)
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, _ = C._trim_mesh(surf, bounds, rev, loops, samples)
        kind = "trim"
    else:
        p, t, _ = C._plane_mesh(surf, rev, loops, samples)[:3]
        kind = "plane"
    ours = uv(surf, p)
    idx = np.nonzero(owner == n - 1)[0]
    # Collinear corners are the neighbours' union points written into this
    # polygon (section 160.3): on face 23 they are 23 of 85 and they inflate
    # MoI's u table from 18 to 41, which read as "we are missing 25 columns".
    if len(idx):
        pts = [real_corners(V[F[i]]) for i in idx]
        pts = np.vstack([q for q in pts if len(q)])
        theirs = uv(surf, pts)
    else:
        theirs = np.zeros((0, 2))
    for ax, name in ((0, "u"), (1, "v")):
        a = dedupe(ours[:, ax])
        b = dedupe(theirs[:, ax])
        if not len(a) or not len(b):
            continue
        span = max(b.max() - b.min(), 1e-9)
        tol = TOL
        # recall: every MoI boundary that we also have
        d = np.abs(b[:, None] - a[None, :]).min(1)
        recall = float((d <= tol).mean())
        # precision: every one of ours that MoI also has
        e = np.abs(a[:, None] - b[None, :]).min(1)
        precis = float((e <= tol).mean())
        near = d[d <= tol]
        print("%4d %-6s %3s %5d %5d %6.2f %6.2f %6.4f %6.4f"
              % (n, kind, name, len(a), len(b), recall, precis, tol,
                 float(near.mean()) if len(near) else np.nan))
