"""Per-face cell ledger: our pre-triangulation cells against MoI's polygons.

    python tests/_scratch/cell_ledger.py [def] [angle]

Section 160 moved the target from triangles to cells (743 against 481) but never
printed the gap per face, so "where the 262 extra cells are" was still a guess.
This probe separates the two reasons a face can carry more cells than MoI:

  density   our cells cover the same surface with more, smaller pieces
            (triangle count is also higher than MoI's);
  shape     the same triangulation cut into quads instead of MoI's n-gons
            (triangle count matches, cell count is ~2x).

Only the first is a paving difference worth implementing.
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
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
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


print("%4s %-7s %6s %6s %6s %7s %6s %6s  %s"
      % ("face", "kind", "cells", "tris", "polys", "mtris", "ratio", "nside", "verdict"))
tot = [0, 0, 0, 0]
rows = []
for k, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if sides:
        p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        cells = int(sides[2]["cells"]) * int(sides[0]["cells"])
        kind = "%dx%d" % (sides[2]["cells"], sides[0]["cells"])
    elif sides is None:
        p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        cells = max(len(t) // 2, 1)
        kind = "trim"
    else:
        p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        cells = max(len(t) // 2, 1)
        kind = "plane"
    idx = np.nonzero(owner == k)[0]
    polys = len(idx)
    mtris = int(sum(len(F[i]) - 2 for i in idx))
    nsides = float(np.mean([len(F[i]) for i in idx])) if polys else 0.0
    ratio = cells / max(polys, 1)
    if polys == 0:
        verdict = "-"
    elif ratio < 1.35 and len(t) <= mtris * 1.1:
        verdict = "same"
    elif len(t) <= mtris * 1.1:
        verdict = "shape"
    else:
        verdict = "density"
    tot[0] += cells
    tot[1] += len(t)
    tot[2] += polys
    tot[3] += mtris
    rows.append((len(t) - mtris, k + 1, kind, cells, len(t), polys, mtris, ratio, verdict))
    print("%4d %-7s %6d %6d %6d %7d %6.2f %6.2f  %s"
          % (k + 1, kind, cells, len(t), polys, mtris, ratio, nsides, verdict))
print("%4s %-7s %6d %6d %6d %7d %6.2f"
      % ("tot", "", tot[0], tot[1], tot[2], tot[3], tot[0] / max(tot[2], 1)))
print()
print("density first (our tris - MoI tris):")
for d, k, kind, cells, tris, polys, mtris, ratio, verdict in sorted(rows, reverse=True)[:9]:
    print("  face %2d %-6s cells %4d/%-4d tris %4d/%-4d %+5d  %s"
          % (k, kind, cells, polys, tris, mtris, d, verdict))
