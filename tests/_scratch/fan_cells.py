"""Read MoI's cell boundaries on a one-row strip, and what they are equal in.

    python tests/_scratch/fan_cells.py [def] [faces]

For faces 13/14/18/19 the two oracle readings disagree (``moi_per_face``: 6/7/6/7
polygons; ``strip_ledger``: 11/12/9/10 "columns").  The difference is that a
polygon on these faces carries extra *collinear* vertices along its v=0 / v=1
edges -- the boundary curve's own samples, which ``moi_grid`` counted as columns.

This probe takes each polygon's own u extremes as its two cell boundaries, then
asks whether the resulting cells are equal in parameter or equal in arc length.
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
WANT = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "13,14,18,19").split(",")]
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


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    return pr.LowerDistanceParameters() if pr.NbPoints() else None


def arc(curve, a, b, n=401):
    ts = np.linspace(a, b, n)
    p = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    return float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())


print("%4s %6s %6s  %s" % ("face", "polys", "cells", "u boundaries (MoI)"))
data = {}
for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    segs = []
    for i in idx:
        us = [uv_of(surf, V[j]) for j in F[i]]
        us = [u[0] for u in us if u is not None]
        if us:
            segs.append((min(us), max(us)))
    segs.sort()
    bnd = [segs[0][0]] + [s[1] for s in segs]
    # contiguity check: each poly's max is the next one's min
    bad = [(round(segs[i][1], 5), round(segs[i + 1][0], 5))
           for i in range(len(segs) - 1) if abs(segs[i][1] - segs[i + 1][0]) > 1e-4]
    print("%4d %6d %6d  %s%s" % (n, len(idx), len(bnd) - 1,
                                 " ".join("%.5f" % x for x in bnd),
                                 "" if not bad else "  GAPS %s" % bad))
    data[n] = (surf, bounds, rev, bnd)

print()
print("cell size in %-8s %-9s %-9s %-9s   equal in?" % ("v", "param", "arc(v=0)", "arc(v=1)"))
for n, (surf, bounds, rev, bnd) in data.items():
    out = []
    for vv in (0.0, 0.5, 1.0):
        curve, a, b = C._iso(surf, bounds, 0, vv)
        seg = [arc(curve, x, y) for x, y in zip(bnd[:-1], bnd[1:])]
        out.append(seg)
    dp = [y - x for x, y in zip(bnd[:-1], bnd[1:])]
    def spread(xs):
        return (max(xs) - min(xs)) / (sum(xs) / len(xs))
    print("face %2d  n=%d  dparam %.5f (spread %.3f)  arc v0 %.2f (spread %.4f)  "
          "v1 %.2f (spread %.4f)  v.5 %.2f (spread %.4f)"
          % (n, len(bnd) - 1, sum(dp) / len(dp), spread(dp),
             sum(out[0]) / len(out[0]), spread(out[0]),
             sum(out[2]) / len(out[2]), spread(out[2]),
             sum(out[1]) / len(out[1]), spread(out[1])))
    print("        per-cell arc at v=0.5: %s"
          % " ".join("%.1f" % x for x in out[1]))
    print("        total arc v=0.5 %.1f mm, n from 12 deg rule? our kind %s"
          % (sum(out[1]), (sides and "%dx%d" % (sides[2]["cells"], sides[0]["cells"]))))
