"""How far are the six trim faces' edges from an iso line?

    python tests/_scratch/def5_gap.py 5 779 32 33 780 34 781

Same measurement ``_iso_side`` makes, but reported per edge so the number that
decides the route is visible.  ``ISO_FIT`` is 5e-3 mm.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def edge_uv(edge, face, samples=17):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.TopoDS import TopoDS

    c3 = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
    a, b = c3.FirstParameter(), c3.LastParameter()
    ts = [a + (b - a) * i / (samples - 1.0) for i in range(samples)]
    return np.asarray([c3.Value(t).Coord() for t in ts])


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots

    ident = int(sys.argv[1])
    want = [int(x) for x in sys.argv[2:]]
    doc, _ = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)

    for i in want:
        surf, bounds, rev, loops, sides = faces[i]
        u0, u1, v0, v1 = (float(b) for b in bounds)
        print("#%d %s bounds %s loops %s" % (
            i, surf.GetType(), np.round([u0, u1, v0, v1], 4).tolist(),
            [len(l) for l in loops]))
        worst_all = 0.0
        for loop in loops:
            for key, inverted in loop:
                pts = edge_uv(edges.FindKey(key), i)
                best = (np.inf, None)
                for axis in (0, 1):
                    for at, name in ((u0, "u=0"), (u1, "u=1"), (v0, "v=0"), (v1, "v=1")):
                        if (axis == 0) != (name.startswith("u")):
                            continue
                        # iso curve: project each 3D sample onto it via the surface
                        srf = surf.Surface().Surface()
                        if axis == 0:
                            # u = at, v free: find v by projecting on the iso line
                            vs = np.linspace(v0, v1, 257)
                            line = np.asarray([surf.Value(at, v).Coord() for v in vs])
                        else:
                            us = np.linspace(u0, u1, 257)
                            line = np.asarray([surf.Value(u, at).Coord() for u in us])
                        d = np.linalg.norm(pts[:, None, :] - line[None, :, :], axis=2).min(axis=1)
                        if d.max() < best[0]:
                            best = (float(d.max()), name)
                worst_all = max(worst_all, best[0])
                print("   edge %-5d worst %.4e mm  on %s" % (key, best[0], best[1]))
        print("   face worst %.4e mm  (ISO_FIT %.1e)" % (worst_all, cad_cells.ISO_FIT))


if __name__ == "__main__":
    main()
