"""What CAD face is index N?  Type, UV bounds, loops, iso sides.

    python tests/_scratch/def5_face.py 5 39 771 780 33 770 76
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

    ident = int(sys.argv[1])
    want = [int(x) for x in sys.argv[2:]]
    doc, _label = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    print("faces %d, edges %d" % (len(faces), edges.Extent()))
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    from OCP.TopExp import TopExp_Explorer
    from OCP.TopAbs import TopAbs_FACE, TopAbs_SHELL
    from OCP.TopoDS import TopoDS
    tri_of = []
    it = TopExp_Explorer(shape, TopAbs_FACE)
    while it.More():
        f = TopoDS.Face_s(it.Current())
        loc = TopLoc_Location()
        m = BRep_Tool.Triangulation_s(f, loc)
        tri_of.append(0 if m is None else m.NbTriangles())
        it.Next()
    print("source triangles per face: total %d, max %d" % (sum(tri_of), max(tri_of)))
    for i in want:
        surf, bounds, reverse, loops, sides = faces[i]
        kind = "plane" if sides == {} else ("trim" if sides is None else "grid")
        print("\n#%d  %s  GetType %s  reverse %s  bounds %s  source tris %d" % (
            i, kind, surf.GetType(), reverse,
            np.round(np.ravel(bounds), 4).tolist(), tri_of[i]))
        print("   loops %s" % [len(l) for l in loops])
        try:
            chains = []
            for loop in loops:
                pieces = []
                for k, rev in loop:
                    e = edges.FindKey(k)
                    a, b = e.FirstParameter(), e.LastParameter()
                    pts = np.asarray([e.Value(a + (b - a) * t / 32.).Coord()
                                      for t in range(33)])
                    pieces.append(pts[::-1] if rev else pts)
                chains.append(np.vstack([q if not j else q[1:]
                                         for j, q in enumerate(pieces)]))
            uv = [np.asarray(r) for r in cad_cells._surface_uv(surf, bounds, chains)]
            for j, r in enumerate(uv):
                print("   ring %d: %d pts, u %s  v %s  (bbox of 3D %s .. %s)" % (
                    j, len(r), np.round([r[:, 0].min(), r[:, 0].max()], 4).tolist(),
                    np.round([r[:, 1].min(), r[:, 1].max()], 4).tolist(),
                    np.round(chains[j].min(0), 2), np.round(chains[j].max(0), 2)))
            flat = np.vstack(uv)
            span = np.ptp(flat, 0)
            print("   uv span %s" % np.round(span, 4).tolist())
            cols = cad_cells._cut_columns(uv, span[0] * 1e-9, max(span[1] * 1e-9, 1e-12))
            print("   columns %d" % len(cols))
            print("   boundary sag %.6f" % cad_cells._boundary_sag(surf, uv))
        except Exception as exc:                  # noqa: BLE001
            print("   uv probe failed: %s: %s" % (type(exc).__name__, exc))
        if sides:
            for k, entry in sorted(sides.items()):
                print("   side %d: %d segs, span %s, cells %s, pole %s" % (
                    k, len(entry["segs"]), np.round(np.ravel(entry["span"]), 3).tolist(),
                    entry["cells"], entry["pole"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
