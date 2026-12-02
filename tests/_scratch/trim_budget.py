"""Grade a trim face's boundary with the same ruler it grades its interior.

    python tests/_scratch/trim_budget.py [def]

``_trim_mesh`` hands BRepMesh a deflection of ``_TRIM_SAG * chord``, where
``chord`` is the mean boundary segment.  Nothing checks the boundary itself
against that number, and a trim boundary has no grid row beside it to hide a
coarse chord: Hull4's edge 82 runs 3388.9 mm, turns 8.6 deg, asks for one cell
and leaves a single chord 64 mm off the curve -- the part's worst deviation.

This prints, per trim face and per boundary edge, the segment count, the worst
sag of the sampled polyline, the face's own budget, and the count the budget
would ask for.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRep import BRep_Tool
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9


def segment_sag(curve, a, b, n):
    """Worst distance between the curve and the equal-arc chord it is replaced by."""
    if n < 1:
        return 0.0
    ts = np.linspace(a, b, 200)
    pts = np.array([curve.Value(float(t)).Coord() for t in ts])
    arc = np.concatenate([[0.0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    if arc[-1] <= 1e-9:
        return 0.0
    knots = np.interp(np.linspace(0.0, arc[-1], n + 1), arc, ts)
    worst = 0.0
    for i in range(n):
        p0 = np.asarray(curve.Value(float(knots[i])).Coord())
        p1 = np.asarray(curve.Value(float(knots[i + 1])).Coord())
        chord = p1 - p0
        span = float(np.linalg.norm(chord))
        if span <= 1e-9:
            continue
        step = chord / span
        inside = pts[(ts >= knots[i]) & (ts <= knots[i + 1])]
        if not len(inside):
            continue
        off = inside - p0
        along = np.clip(off @ step, 0.0, span)
        worst = max(worst, float(np.linalg.norm(off - np.outer(along, step), axis=1).max()))
    return worst


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    grid = set()
    for _, _, _, _, sides in faces:
        if sides:
            for entry in sides.values():
                for key, _ in entry["segs"]:
                    grid.add(key)

    print("%4s %5s %6s %9s %9s %6s %6s" %
          ("face", "edge", "cells", "seg sag", "budget", "need", "now"))
    worst = 0.0
    for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides is not None:
            continue
        ring = np.vstack([samples[k][::-1] if r else samples[k] for k, r in loops[0]])
        rim = float(np.linalg.norm(np.roll(ring, -1, axis=0) - ring, axis=1).sum())
        chord = rim / max(len(ring), 1)
        budget = C._TRIM_SAG * chord
        for key, inverted in loops[0]:
            if key in grid:
                continue
            edge = TopoDS.Edge_s(edges.FindKey(key))
            if BRep_Tool.Degenerated_s(edge):
                continue
            curve = BRepAdaptor_Curve(edge)
            a, b = curve.FirstParameter(), curve.LastParameter()
            n = counts.get(key, 1)
            sag = segment_sag(curve, a, b, n)
            need = n
            while segment_sag(curve, a, b, need) > budget and need < 64:
                need *= 2
            flag = "  <-- " if need > n else ""
            if need > n:
                print("%4d %5d %6d %9.2f %9.2f %6d %6d%s"
                      % (fi + 1, key, n, sag, budget, need, n, flag))
            worst = max(worst, sag / max(budget, 1e-9))
    print("worst sag/budget %.3f" % worst)


if __name__ == "__main__":
    main()
