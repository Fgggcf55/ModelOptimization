"""Where does MoI put its boundary points along one side?

The per-side counts (round 147) say MoI uses 22 and 19 where we use 33 and 28 on the
same two 1116 mm edges.  A count alone cannot say which rule produced it; the spacing
can.  This prints each point's arc-length fraction along the edge it lies on, so the
pattern (uniform in arc, uniform in parameter, dyadic bisection) is visible.

    python tests/_scratch/_moi_spacing.py [def] [face] [side]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2] if len(sys.argv) > 2 else 21)
SIDE = int(sys.argv[3] if len(sys.argv) > 3 else 2)
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
OBJ = Path("D:/moi_capture/_oracle/hull4_moi.obj")
OWNER = Path("tests/_scratch/_out/moi_owner.json")
MOI_AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])


def load_moi():
    verts, polys = [], []
    for line in OBJ.open(encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            polys.append([int(token.split("/")[0]) - 1 for token in line.split()[1:]])
    owner = np.asarray(json.loads(OWNER.read_text())["owner"])
    return np.asarray(verts, float) @ MOI_AXES.T, polys, owner


vertices, polys, owner = load_moi()
_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
surf, bounds, reverse, loops, sides = faces[FACE - 1]

keys = [key for loop in loops for key, _ in loop]
curves = []
for key in keys:
    adaptor = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
    first, last = adaptor.FirstParameter(), adaptor.LastParameter()
    dense = np.asarray([adaptor.Value(float(t)).Coord()
                        for t in np.linspace(first, last, 400)])
    curves.append((key, classes.get(FACE - 1, {}).get(key), adaptor, dense,
                   float(GCPnts_AbscissaPoint.Length_s(adaptor, first, last))))

used = np.unique(np.concatenate([p for k, p in enumerate(polys) if owner[k] == FACE - 1]))
SIDE_MM = 0.05
rows = []
for point in vertices[used]:
    best = (1e9, None, None)
    for key, side, adaptor, dense, length in curves:
        a = dense[:-1]
        d = np.diff(dense, axis=0)
        length2 = np.maximum((d * d).sum(1), 1e-24)
        t = np.clip(((point - a) * d).sum(1) / length2, 0.0, 1.0)
        closest = a + d * t[:, None]
        distance = float(np.linalg.norm(closest - point, axis=1).min())
        if distance < best[0]:
            best = (distance, key, adaptor)
    if best[0] > SIDE_MM or best[1] is None or curves[[c[0] for c in curves].index(best[1])][1] != SIDE:
        continue
    key, side, adaptor, dense, length = curves[[c[0] for c in curves].index(best[1])]
    a, b = adaptor.FirstParameter(), adaptor.LastParameter()
    # Parameter of the point: nearest of a fine grid, then its arc distance from a.
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    from OCP.gp import gp_Pnt
    projection = GeomAPI_ProjectPointOnCurve(gp_Pnt(*point), adaptor.Curve().Curve(), a, b)
    if not projection.NbPoints():
        continue
    t = projection.LowerDistanceParameter()
    try:
        arc = float(GCPnts_AbscissaPoint.Length_s(adaptor, a, float(t)))
    except Exception:
        continue
    rows.append((key, arc / max(length, 1e-9), (float(t) - a) / max(b - a, 1e-9), length))

rows.sort(key=lambda item: (item[0], item[1]))
print("face %d side %d: %d boundary points" % (FACE, SIDE, len(rows)))
for key, arc_fraction, param_fraction, length in rows:
    print("  edge %-4d arc %.5f  param %.5f  (len %.1f mm)" % (key, arc_fraction, param_fraction, length))
steps = np.diff(sorted(round(r[1], 5) for r in rows))
print("arc steps: %s" % np.round(steps, 5).tolist()[:30])
