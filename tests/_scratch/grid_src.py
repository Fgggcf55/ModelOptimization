"""Which of the three numbers decides a grid face's row count."""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def main():
    doc, label = cad_source.read_definition(STORE / "9.xbf")
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    policy = (12.0, 0.0, 35.0)
    for which in (11, 12, 13, 14, 22, 23, 26):
        surf, bounds, rev, loops, sides = faces[which - 1]
        a0 = C._axis_count(surf, bounds, 0, policy, 240000, which)
        a1 = C._axis_count(surf, bounds, 1, policy, 240000, which)
        row = []
        for pair in (0, 2):
            for key, _ in sides[pair]["segs"]:
                curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
                row.append(
                    (pair, key,
                     C._curve_count(curve, curve.FirstParameter(),
                                    curve.LastParameter(), *policy, 240000))
                )
        print("face %2d  axis0 %2d  axis1 %2d  edges %s"
              % (which, a0, a1, [(p, k, n) for p, k, n in row]))


if __name__ == "__main__":
    main()
