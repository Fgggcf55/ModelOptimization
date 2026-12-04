"""How far do MoI's own polygons sit from the surface, on the faces where we
disagree about the column count?

    python tests/_scratch/moi_sag.py [def] [angle] [face,face,...]

``_redistribute`` moves cells until the worst grid cell reads under a sag target
(``FB_REDIST_MM``, 0.5 mm).  On faces 14/19 that target refuses MoI's 7 columns and
asks for 8.  The obvious question -- and one this project has never asked -- is what
MoI's own polygons read on the same ruler.

The ruler is ``_cell_measure``'s: project the probes inside a cell (edge midpoints,
the diagonal's midpoint, both triangles' centroids) onto the surface and take the
largest distance.  Here the cells are MoI's polygons instead of our grid cells, and
the probes are the polygon's own: every edge midpoint, the centroid, and the
centroid of each fan triangle from the polygon's first corner.  That is the same
set ``deviation.py`` grades the export on, restricted to one face.

For comparison the same face is measured on our grid at a range of column counts,
so the number that matters -- "how many columns does the 0.5 mm target buy, and does
MoI spend more sag than that" -- is on one screen.
"""
import json
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
WANT = ([int(x) for x in sys.argv[3].split(",")] if len(sys.argv) > 3
        else [13, 14, 18, 19])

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
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])


def sag(srf, pts):
    worst = 0.0
    for q in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in q]), srf)
        if pr.NbPoints():
            worst = max(worst, pr.LowerDistance())
    return worst


print("%4s %6s %9s %9s   %s" % ("face", "polys", "MoI sag", "ring max", "our grid sag by column count"))
for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    srf = surf.Surface().Surface()
    idx = np.where(owner == n - 1)[0]
    probes = []
    rings = 0
    for i in idx:
        R = V[F[i]]
        rings = max(rings, len(R))
        m = len(R)
        for j in range(m):
            probes.append((R[j] + R[(j + 1) % m]) * 0.5)
        probes.append(R.mean(0))
        for j in range(1, m - 1):
            probes.append((R[0] + R[j] + R[j + 1]) / 3.0)
    mine = sag(srf, probes)

    cols = []
    for k in (5, 6, 7, 8, 9, 10):
        try:
            got = C._cell_measure(surf, bounds, rev, k, 1)
            cols.append("%d:%.3f" % (k, got[0]))
        except Exception as exc:
            cols.append("%d:%s" % (k, type(exc).__name__))
    print("%4d %6d %9.3f %9d   %s"
          % (n, len(idx), mine, rings, "  ".join(cols)))
