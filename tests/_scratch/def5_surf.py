"""Measure a BSpline face's own area, and what its trim rings look like in UV.

    python tests/_scratch/def5_surf.py 5 39 771 780 33
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))

STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def surf_area(surf, bounds, n=120):
    u0, u1, v0, v1 = bounds
    us = np.linspace(u0, u1, n + 1)
    vs = np.linspace(v0, v1, n + 1)
    U, V = np.meshgrid(us, vs, indexing="ij")
    pts = np.empty(U.shape + (3,))
    ders_u = np.empty(U.shape + (3,))
    ders_v = np.empty(U.shape + (3,))
    for i in range(U.shape[0]):
        for j in range(U.shape[1]):
            p = surf.Value(U[i, j], V[i, j])
            du = surf.DN(U[i, j], V[i, j], 1, 0)
            dv = surf.DN(U[i, j], V[i, j], 0, 1)
            pts[i, j] = (p.X(), p.Y(), p.Z())
            ders_u[i, j] = (du.X(), du.Y(), du.Z())
            ders_v[i, j] = (dv.X(), dv.Y(), dv.Z())
    cell = np.cross(ders_u[:-1, :-1] + ders_u[1:, 1:], ders_v[:-1, :-1] + ders_v[1:, 1:])
    du = (u1 - u0) / n
    dv = (v1 - v0) / n
    a = 0.5 * np.linalg.norm(cell, axis=2) * du * dv
    return float(a.sum()), pts


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopoDS import TopoDS

    ident = int(sys.argv[1])
    want = [int(x) for x in sys.argv[2:]]
    doc, _label = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    for i in want:
        surf, bounds, reverse, loops, sides = faces[i]
        kind = "plane" if sides == {} else ("trim" if sides is None else "grid")
        area, pts = surf_area(surf, bounds, 80)
        print("\n#%d %s %s bounds %s" % (i, kind, surf.GetType(), np.round(bounds, 4).tolist()))
        print("   bspline area (over whole UV box) %.2f mm2" % area)
        print("   vertex extent %s .. %s" % (np.round(pts.reshape(-1, 3).min(0), 2),
                                              np.round(pts.reshape(-1, 3).max(0), 2)))
        print("   loops %s" % [len(l) for l in loops])
        for j, loop in enumerate(loops):
            chains = []
            for k, rev in loop:
                c = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(k)))
                a, b = c.FirstParameter(), c.LastParameter()
                q = np.asarray([c.Value(a + (b - a) * t / 16.).Coord() for t in range(17)])
                chains.append(q[::-1] if rev else q)
            chain = np.vstack([q if not n else q[1:] for n, q in enumerate(chains)])
            uv = np.asarray(cad_cells._surface_uv(surf, bounds, [chain])[0])
            print("   loop %d: %d pts 3D %s .. %s" % (j, len(chain),
                                                      np.round(chain.min(0), 2),
                                                      np.round(chain.max(0), 2)))
            print("        uv %s .. %s" % (np.round(uv.min(0), 4), np.round(uv.max(0), 4)))
        if sides:
            for k, entry in sorted(sides.items()):
                print("   side %d: %d segs span %s cells %s" % (
                    k, len(entry["segs"]), np.round(np.ravel(entry["span"]), 3).tolist(),
                    entry["cells"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
