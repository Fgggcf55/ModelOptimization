"""How many trim faces are really rectangular domains refused by pcurve noise?

    python tests/_scratch/def5_rect.py 5 [def ...]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def near_iso(surf, bounds, edge, face, samples=17, tol=5e-3):
    """Distance from the 3D edge to the nearest uv bound, as an iso line."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d

    c2 = BRepAdaptor_Curve2d(edge, face)
    try:
        c3 = BRepAdaptor_Curve(edge)
    except Exception:                             # noqa: BLE001
        return None
    a, b = c2.FirstParameter(), c2.LastParameter()
    ts = [a + (b - a) * i / (samples - 1.) for i in range(samples)]
    uv = np.asarray([c2.Value(t).Coord() for t in ts])
    pts = np.asarray([c3.Value(t).Coord() for t in ts])
    best = None
    for fixed in (0, 1):
        moving = 1 - fixed
        for at in (0, 1):
            v = np.full(samples, bounds[2 * fixed + at])
            fixed_axis = np.full(samples, bounds[2 * fixed + at])
            try:
                q = np.asarray([
                    surf.Value(float(fixed_axis[i]), float(uv[i, 1])).Coord()
                    if fixed == 0 else
                    surf.Value(float(uv[i, 0]), float(fixed_axis[i])).Coord()
                    for i in range(samples)])
            except Exception:                     # noqa: BLE001
                continue
            d = float(np.linalg.norm(q - pts, axis=1).max())
            if best is None or d < best[0]:
                best = (d, 2 * fixed + at)
    return best


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.TopoDS import TopoDS
    from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED

    for ident in [int(x) for x in sys.argv[1:]]:
        doc, _l = read_definition(STORE / f"{ident}.xbf")
        tool, roots = shape_roots(doc)
        shape = tool.GetShape_s(roots.Value(1))
        faces, edges = cad_cells._faces(shape, tolerant=True)
        from OCP.TopExp import TopExp_Explorer
        raw = []
        it = TopExp_Explorer(shape, TopAbs_FACE)
        while it.More():
            raw.append(TopoDS.Face_s(it.Current().Oriented(TopAbs_FORWARD)))
            it.Next()
        trim = [i for i, f in enumerate(faces) if f[4] is None]
        rect = 0
        ok = []
        for i in trim:
            surf, bounds, reverse, loops, sides = faces[i]
            if len(loops) != 1 or len(loops[0]) != 4:
                continue
            rect += 1
            worst = 0.0
            good = True
            for k, rev in loops[0]:
                e = TopoDS.Edge_s(edges.FindKey(k).Oriented(
                    TopAbs_REVERSED if rev else TopAbs_FORWARD))
                got = near_iso(surf, bounds, e, raw[i])
                if got is None or got[0] > 5e-3:
                    good = False
                    break
                worst = max(worst, got[0])
            if good:
                ok.append((i, worst))
        print("def %d: faces %d, trim %d, of which 4-edge %d, on an iso bound %d"
              % (ident, len(faces), len(trim), rect, len(ok)))
        if ok:
            d = np.array([w for _, w in ok])
            print("   worst 3D distance to the iso line: p50 %.2e max %.2e mm"
                  % (np.median(d), d.max()))
            print("   faces %s" % [i for i, _ in ok][:20])
    return 0


if __name__ == "__main__":
    sys.exit(main())
