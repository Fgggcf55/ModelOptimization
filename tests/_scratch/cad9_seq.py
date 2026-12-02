import sys
sys.path.insert(0, 'tests/_scratch')
import numpy as np
from cad9_probe import load_shape
from forgebridge import cad_cells as C

from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.gp import gp_Pnt, gp_Vec

shape = load_shape(int(sys.argv[1]) if len(sys.argv) > 1 else 9)
ex = TopExp_Explorer(shape, TopAbs_EDGE)
rows = []
while ex.More():
    edge = TopoDS.Edge_s(ex.Current()); ex.Next()
    rows.append(edge)

print('edges', len(rows))
for i, edge in enumerate(rows):
    curve = BRepAdaptor_Curve(edge)
    kind = curve.GetType()
    if kind == 0:
        continue
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    seq = []
    for n in (1, 2, 4, 8, 16, 32, 64, 128, 256):
        params = C._parameters(curve, 4 * n, a, b)
        p, t = gp_Pnt(), gp_Vec()
        vec = []
        for q in params:
            curve.D1(q, p, t)
            vec.append(t.Coord())
        bend = C._turn(vec).reshape(n, 4).sum(axis=1)
        seq.append(round(float(np.degrees(np.max(bend))), 2))
    if seq[-1] > 6.0:
        print('edge %3d kind %d len %10.4f  %s' % (i, int(kind), length, seq))
