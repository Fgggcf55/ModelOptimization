"""Which edge makes Hull4 (def 9) exceed the paving budget?

    ./runtime/python.exe tests/_scratch/cad9_probe.py
"""
import base64
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

from forgebridge import cad_cells as C  # noqa: E402


def load_shape(ident):
    from OCP.XCAFDoc import XCAFDoc_ShapeTool
    from forgebridge import cad_source
    store = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"
    doc, label = cad_source.read_definition(store / f"{ident}.xbf")
    tool, roots = cad_source.shape_roots(doc)
    return XCAFDoc_ShapeTool.GetShape_s(label)


def main():
    ident = int(sys.argv[1]) if len(sys.argv) > 1 else 9
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.GCPnts import GCPnts_AbscissaPoint
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_EDGE
    from OCP.TopoDS import TopoDS

    shape = load_shape(ident)
    seen = set()
    ex = TopExp_Explorer(shape, TopAbs_EDGE)
    rows = []
    while ex.More():
        edge = TopoDS.Edge_s(ex.Current())
        ex.Next()
        key = hash(edge.TShape())
        if key in seen:
            continue
        seen.add(key)
        curve = BRepAdaptor_Curve(edge)
        a, b = curve.FirstParameter(), curve.LastParameter()
        length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
        rows.append((curve.GetType(), length, a, b, edge))
    print("edges", len(rows))
    kinds = {}
    for k, *_ in rows:
        kinds[k] = kinds.get(k, 0) + 1
    print("kinds", kinds, "(0=line 1=circle 2=ellipse 3=hyperbola 4=parabola 5=bezier 6=bspline 7=offset 8=other)")

    worst = []
    for kind, length, a, b, edge in rows:
        if kind == 0:
            continue
        curve = BRepAdaptor_Curve(edge)
        n, last = 1, 0.0
        while n <= 4096:
            params = C._parameters(curve, 4 * n, a, b)
            vectors = []
            from OCP.gp import gp_Pnt, gp_Vec
            p, t = gp_Pnt(), gp_Vec()
            for q in params:
                curve.D1(q, p, t)
                vectors.append(t.Coord())
            bend = C._turn(vectors).reshape(n, 4).sum(axis=1)
            last = float(np.max(bend))
            if last < np.radians(0.95 * 12.0):
                break
            n *= 2
        worst.append((last, kind, length, n, a, b))
    worst.sort(reverse=True)
    for last, kind, length, n, a, b in worst[:8]:
        print("bend %8.2f deg  kind %d  len %10.3f  n %5d  params %.6f..%.6f"
              % (np.degrees(last), kind, length, n, a, b))


if __name__ == "__main__":
    main()
