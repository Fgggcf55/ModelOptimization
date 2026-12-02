"""Would a 3D iso test put more faces on the grid path?  (no product change)

    python tests/_scratch/def5_iso.py 5 [def...]
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"

FIT = 5e-3


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots
    from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Curve2d
    from OCP.GeomAbs import GeomAbs_Line, GeomAbs_BSplineCurve
    from OCP.TopoDS import TopoDS
    from OCP.TopAbs import TopAbs_FORWARD, TopAbs_REVERSED

    real = cad_cells._domain_side
    hits = []

    def patched(edge, face, bounds):
        try:
            return real(edge, face, bounds), False
        except cad_cells.UnsupportedSurface:
            pass
        c2 = BRepAdaptor_Curve2d(edge, face)
        kind = c2.GetType()
        first, last = c2.FirstParameter(), c2.LastParameter()
        if kind not in (GeomAbs_Line, GeomAbs_BSplineCurve):
            raise cad_cells.UnsupportedSurface("non-isoparametric trim")
        ends = np.array([c2.Value(t).Coord() for t in (first, last)])
        c3 = BRepAdaptor_Curve(edge)
        ts = [first + (last - first) * i / 16. for i in range(17)]
        uv = np.asarray([c2.Value(t).Coord() for t in ts])
        pts = np.asarray([c3.Value(t).Coord() for t in ts])
        box = np.asarray(bounds).reshape(2, 2)
        best = None
        for fixed in (0, 1):
            for at in (0, 1):
                value = float(box[fixed, at])
                q = np.asarray([
                    surf[0].Value(value, float(uv[i, 1])).Coord() if fixed == 0
                    else surf[0].Value(float(uv[i, 0]), value).Coord()
                    for i in range(17)])
                d = float(np.linalg.norm(q - pts, axis=1).max())
                if best is None or d < best[0]:
                    best = (d, 2 * fixed + at)
        if best is None or best[0] > FIT:
            raise cad_cells.UnsupportedSurface("trim cuts the UV rectangle")
        moving = 0 if best[1] < 2 else 1
        lo, hi = float(ends[:, moving].min()), float(ends[:, moving].max())
        hits.append((best[1], best[0]))
        return (best[1], (lo, hi), bool(ends[0, moving] > ends[1, moving])), True

    surf = [None]

    def sides(surf_adaptor, face, bounds, loops, edges):
        surf[0] = surf_adaptor
        out = {}
        for loop in loops:
            for key, rev in loop:
                e = TopoDS.Edge_s(edges.FindKey(key).Oriented(
                    TopAbs_REVERSED if rev else TopAbs_FORWARD))
                got, fitted = patched(e, face, bounds)
                side, span, inverted = got
                entry = out.setdefault(
                    side, {"segs": [], "spans": [], "pole": False, "span": span,
                           "cells": 0, "fitted": False})
                if cad_cells.BRep_Tool.Degenerated_s(e):
                    entry["pole"] = True
                else:
                    entry["segs"].append((key, inverted, span))
                    entry["fitted"] = entry["fitted"] or fitted
        if len(out) != 4:
            raise cad_cells.UnsupportedSurface("incomplete rectangular domain")
        cad_cells._order_sides(out, bounds)
        return out

    cad_cells._domain_side = lambda e, f, b: patched(e, f, b)[0]
    cad_cells._domain_sides = sides
    try:
        for ident in [int(x) for x in sys.argv[1:]]:
            hits.clear()
            doc, _l = read_definition(STORE / f"{ident}.xbf")
            tool, roots = shape_roots(doc)
            shape = tool.GetShape_s(roots.Value(1))
            faces, edges = cad_cells._faces(shape, tolerant=True)
            trim = [i for i, f in enumerate(faces) if f[4] is None]
            grid = [i for i, f in enumerate(faces) if f[4]]
            fit = sorted({h[0] for h in hits})
            print("def %d: faces %d -> grid %d, trim %d (%d edges rescued, sides %s)"
                  % (ident, len(faces), len(grid), len(trim), len(hits), fit))
            if hits:
                d = np.array([h[1] for h in hits])
                print("   rescued edge distance p50 %.2e max %.2e mm" % (
                    np.median(d), d.max()))
            cells = 0
            for i in grid:
                sg = faces[i][4]
                try:
                    nv = cad_cells._side_cells(sg, 12.0)
                    cells += 2 * nv[0] * nv[1]
                except Exception as exc:          # noqa: BLE001
                    print("   face %d cell probe failed: %s" % (i, exc))
            print("   grid cells at 12 deg (all grid faces): %d" % cells)
    finally:
        cad_cells._domain_side = real
        del cad_cells._domain_sides
    return 0


if __name__ == "__main__":
    sys.exit(main())
