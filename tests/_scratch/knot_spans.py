"""Are MoI's initial cells the surface's own knot spans?

    python tests/_scratch/knot_spans.py [def] [face ...]

Section 162 reads SubdivideNode (0x18049c508): every split is at the *middle* of
the node with a SnapToKnots of span/10000 -- which, from the whole UV domain,
can only produce boundaries at dyadic fractions of the parameter.  The oracle's
plate face instead carries boundaries at 0.0233 / 0.0467 / 0.0934 ..., which are
not dyadic.  Two explanations: the tree starts from something else (the knot
spans), or MoI's parameter is not OCP's.

This probe prints the surface's knot spans and the MoI cell boundaries on the
same face, both in OCP parameter, so the question is settled by numbers.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_BSplineSurface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def knots(surf, iu):
    from OCP.Geom import Geom_BSplineSurface
    if surf.GetType() != GeomAbs_BSplineSurface:
        return np.zeros(0), "type %s" % surf.GetType()
    g = surf.Surface().Surface()

    n = g.NbUKnots() if iu else g.NbVKnots()
    out = []
    for i in range(1, n + 1):
        out.append(g.UKnots().Array1().Value(i) if iu else g.VKnots().Array1().Value(i))
    m = g.UDegree() if iu else g.VDegree()
    ma = g.UMultiplicities() if iu else g.VMultiplicities()
    mult = [ma.Array1().Value(i) if hasattr(ma, "Array1") else ma.Value(i) for i in range(1, n + 1)]
    return np.array(out), "deg %d mult %s" % (m, mult)


for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    print("=" * 70)
    print("face %d   kind %s   uv bounds %s"
          % (n, sides and "%dx%d" % (sides[2]["cells"], sides[0]["cells"]), np.round(bounds, 4).tolist()))
    for iu in (True, False):
        k, info = knots(surf, iu)
        print("  %s knots %d  %s" % ("u" if iu else "v", len(k), info))
        if len(k):
            print("    " + " ".join("%.4f" % x for x in k))
    idx = np.where(owner == n - 1)[0]
    if not len(idx):
        continue
    pts = V[np.unique(np.concatenate([F[i] for i in idx]))]
    uv = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
        uv.append(pr.LowerDistanceParameters() if pr.NbPoints() else (np.nan, np.nan))
    uv = np.array(uv)
    us = np.unique(np.round(uv[:, 0], 4))
    vs = np.unique(np.round(uv[:, 1], 4))
    print("  MoI polygons %d, distinct u %d, distinct v %d" % (len(idx), len(us), len(vs)))
    print("    u " + " ".join("%.4f" % x for x in us[:24]))
    print("    v " + " ".join("%.4f" % x for x in vs[:12]))
