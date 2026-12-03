"""How straight is an edge, in millimetres and in degrees.

The density grading doubles a count when the curve's bend is concentrated, and
on Hull4's strips 13/14/18/19 it doubles 8 cells to 16 on edges the BRep calls
straight.  This reads the two numbers that could separate noise from bend: the
worst distance of the samples from the chord, and the total turn of the polyline.

    ./runtime/python.exe tests/_scratch/edge_straightness.py 9 28 29 31 34 82
"""

import sys
from pathlib import Path

sys.path.insert(0, "app")
sys.path.insert(0, "tests")

import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    definition = sys.argv[1] if len(sys.argv) > 1 else "9"
    keys = [int(k) for k in sys.argv[2:]] or [29, 31, 34]
    doc, label = cad_source.read_definition(STORE / ("%s.xbf" % definition))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    _, edges = C._faces(shape, tolerant=True)
    for key in keys:
        curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
        a, b = curve.FirstParameter(), curve.LastParameter()
        length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
        ts = np.linspace(a, b, 2001)
        pts = np.array([curve.Value(float(t)).Coord() for t in ts])
        chord = pts[-1] - pts[0]
        span = float(np.linalg.norm(chord))
        if span > 1e-6:
            axis = chord / span
            off = pts - pts[0]
            perp = off - np.outer(off @ axis, axis)
            worst = float(np.linalg.norm(perp, axis=1).max())
        else:
            worst = float("nan")
        step = np.diff(pts, axis=0)
        turn = C._turn(step)
        degrees = float(np.rad2deg(turn.sum()))
        density = C._edge_density(curve, a, b)
        ratio = float("nan")
        if density is not None:
            arc, rho = density
            cumulative = float(np.sum(0.5 * (rho[1:] + rho[:-1]) * np.diff(arc)))
            ratio = cumulative / max(float(rho.min()), 1e-30)
        print(
            "key %3d type %d len %9.1f  worst off-chord %9.3e mm  "
            "turn %7.3f deg  density ratio %6.3f"
            % (key, int(curve.GetType()), length, worst, degrees, ratio)
        )


if __name__ == "__main__":
    main()
