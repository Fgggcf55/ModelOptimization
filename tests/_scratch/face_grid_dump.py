"""Dump MoI's own cell layout on a CAD face, in that face's uv frame.

    python tests/_scratch/face_grid_dump.py [def] [face,face,...]

``strip_ledger.py`` prints "MoI cols x rows" per face, and for the fan strips
(13/14/18/19) it says 11x1 / 12x1 / 9x1 / 10x1 while ``moi_per_face.py`` counts
6 / 7 / 6 / 7 polygons on the same faces.  Two readings of the same oracle, one
of them must be wrong.  This probe prints the raw uv corners of every polygon
bound to the face, so the disagreement is settled by the numbers rather than by
which probe is newer.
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
    if not pr.NbPoints():
        return None
    return pr.LowerDistanceParameters()


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    idx = np.where(owner == n - 1)[0]
    print("=" * 72)
    print("face %d   MoI polygons %d   our kind %s" % (n, len(idx), sides and
          "%dx%d" % (sides[2]["cells"], sides[0]["cells"])))
    if not len(idx):
        continue
    rows = []
    for i in idx:
        poly = F[i]
        uvs = [uv_of(surf, V[j]) for j in poly]
        uvs = [uv for uv in uvs if uv is not None]
        if not uvs:
            continue
        u = sorted(set(round(x[0], 5) for x in uvs))
        v = sorted(set(round(x[1], 5) for x in uvs))
        rows.append((i, len(poly), u, v))
        print("  poly %-3d nv=%d  u=%s" % (i, len(poly), " ".join("%.5f" % x for x in u)))
        print("  %11s  v=%s" % ("", " ".join("%.5f" % x for x in v)))
    allu = sorted(set(x for _, _, u, _ in rows for x in u))
    allv = sorted(set(x for _, _, _, v in rows for x in v))
    # a column is a u value shared by every row of the strip; stagger shows up as
    # rows whose u sets differ
    print("  -> distinct u %d, distinct v %d" % (len(allu), len(allv)))
    print("     u: %s" % " ".join("%.5f" % x for x in allu))
    if len(allv) <= 6:
        for vv in allv:
            sel = sorted(set(u for _, _, u, v in rows if any(abs(x - vv) < 1e-6 for x in v)
                             for u in u))
            print("     v=%.5f  u-set(%d): %s" % (vv, len(sel), " ".join("%.5f" % x for x in sel)))
