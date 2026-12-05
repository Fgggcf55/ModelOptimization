"""Bend profile of a trim-only edge: is its count a 12-degree reading or a crease?

    python tests/_scratch/arc_bend.py [def] [key ...]

Edges 63/65 (face 21) and 103/105 (face 29) carry 28/33 samples on ~1,116 mm of
arc.  MoI's paving puts about 18 there (section 150).  At 18 the chord sag is
0.27 mm, so the sag ruler cannot be asking for 28; that leaves the 12-degree
angle rule and a crease inside the span.  This prints the per-cell turn at a few
counts, plus which half of the edge owns it.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
KEYS = [int(x) for x in sys.argv[2:]] or [63, 65]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

for key in KEYS:
    curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    n = C._curve_count(curve, a, b, 12.0, 0.0, 35.0, 480000)
    print("key %3d len %8.1f  _curve_count %d  (%.1f mm per cell)"
          % (key, length, n, length / n))
    for m in (n, 18, 24, 32):
        ts = C._parameters(curve, 4 * m, a, b)
        from OCP.gp import gp_Pnt, gp_Vec
        p, v = gp_Pnt(), gp_Vec()
        vec = []
        for t in ts:
            curve.D1(t, p, v)
            vec.append(v.Coord())
        turn = np.degrees(C._turn(vec)).reshape(m, 4).sum(1)
        print("   n=%3d  max %6.2f  mean %5.2f  p90 %6.2f  cells>12: %d (at cells %s)"
              % (m, turn.max(), turn.mean(), np.percentile(turn, 90),
                 int((turn > 12).sum()), np.nonzero(turn > 12)[0][:6]))
    sag = C._max_chord_sag(curve, a, b, 18)
    print("   sag at n=18: %.3f mm   (3*L/1000 = %.3f)" % (sag, 3.0 * length / 1000.0))
