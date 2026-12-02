"""Does the adaptor evaluate the same point the projection landed on?

    python tests/_scratch/def5_chk.py 5 39 771
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopoDS import TopoDS

    ident = int(sys.argv[1])
    doc, _l = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    for idx in [int(x) for x in sys.argv[2:]]:
        surf, bounds, reverse, loops, sides = faces[idx]
        raw = surf.Surface().Surface()
        trsf = surf.Trsf()
        det = np.linalg.det(np.array([[trsf.Value(i, j) for j in (1, 2, 3)]
                                      for i in (1, 2, 3)], float))
        print("\n#%d  reverse %s  trsf det %+.6f  form %s  uper %s vper %s" % (
            idx, reverse, det, trsf.Form(), surf.IsUPeriodic(), surf.IsVPeriodic()))
        chain = []
        for k, rev in loops[0]:
            c = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(k)))
            a, b = c.FirstParameter(), c.LastParameter()
            q = np.asarray([c.Value(a + (b - a) * t / 8.).Coord() for t in range(9)])
            chain.append(q[::-1] if rev else q)
        chain = np.vstack([q if not n else q[1:] for n, q in enumerate(chain)])
        uv = np.asarray(cad_cells._surface_uv(surf, bounds, [chain])[0])
        for j in (0, len(chain) // 3, 2 * len(chain) // 3):
            u, v = uv[j]
            p1 = np.asarray(surf.Value(float(u), float(v)).Coord())
            p2 = np.asarray(raw.Value(float(u), float(v)).Coord())
            print("  pt %3d  uv (%.4f, %.4f)  3d %s" % (j, u, v, np.round(chain[j], 3)))
            print("        adaptor %s  d=%.6f" % (np.round(p1, 3),
                                                  np.linalg.norm(p1 - chain[j])))
            print("        raw     %s  d=%.6f" % (np.round(p2, 3),
                                                  np.linalg.norm(p2 - chain[j])))
    return 0


if __name__ == "__main__":
    sys.exit(main())
