"""Where the 4 comes from on a face whose cross direction turns 7 deg."""
import math
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import numpy as np
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    policy = (12.0, 0.0, 35.0)
    for which in (12, 23, 26, 13):
        surf, bounds, rev, loops, sides = faces[which - 1]
        print("\nface %d" % which)
        for axis in (0, 1):
            for fraction in (0.0, 0.5, 1.0):
                curve, a, b = C._iso(surf, bounds, axis, fraction)
                n = C._curve_count(curve, a, b, *policy, 240000)
                params = C._parameters(curve, 4, a, b)
                vecs = []
                for t in params:
                    p, t_ = C.gp_Pnt(), C.gp_Vec()
                    curve.D1(t, p, t_)
                    vecs.append(t_.Coord())
                total = float(np.sum(C._turn(vecs))) * 180 / math.pi
                print("  axis%d frac %.1f kind %d len %.2f curve_count %3d  total turn %6.2f"
                      % (axis, fraction, int(curve.GetType()),
                         C.GCPnts_AbscissaPoint.Length_s(curve, a, b), n, total))


if __name__ == "__main__":
    main()
