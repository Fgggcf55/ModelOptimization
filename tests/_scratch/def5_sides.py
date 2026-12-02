"""Why is a face that looks rectangular in UV sent down the trim path?

    python tests/_scratch/def5_sides.py 5 39 771 780 33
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
    doc, _l = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    for idx in [int(x) for x in sys.argv[2:]]:
        surf, bounds, reverse, loops, sides = faces[idx]
        print("\n#%d bounds %s  loops %s  sides %s" % (
            idx, np.round(bounds, 4).tolist(), [len(x) for x in loops],
            "None" if sides is None else sorted(sides)))
        if sides is not None:
            continue
        face = None
        # rebuild the FORWARD face to retry the side split
        from OCP.TopoDS import TopoDS
        from OCP.TopExp import TopExp_Explorer
        from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD
        it = TopExp_Explorer(shape, TopAbs_FACE)
        n = 0
        while it.More():
            if n == idx:
                face = TopoDS.Face_s(it.Current().Oriented(TopAbs_FORWARD))
                break
            it.Next()
            n += 1
        try:
            got = cad_cells._domain_sides(surf, face, bounds, loops, edges)
            print("   domain sides OK: %s" % sorted(got))
        except Exception as exc:                  # noqa: BLE001
            print("   %s: %s" % (type(exc).__name__, exc))
            # which edge is the odd one out?
            for loop in loops:
                for k, rev in loop:
                    e = TopoDS.Edge_s(edges.FindKey(k).Oriented(
                        __import__("OCP.TopAbs", fromlist=["TopAbs"]).TopAbs_REVERSED
                        if rev else TopAbs_FORWARD))
                    try:
                        side, span, inv = cad_cells._domain_side(e, face, bounds)
                        print("      edge %-6d side %s span %s inv %s" % (
                            k, side, np.round(np.ravel(span), 3).tolist(), inv))
                    except Exception as exc2:     # noqa: BLE001
                        print("      edge %-6d %s: %s" % (k, type(exc2).__name__, exc2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
