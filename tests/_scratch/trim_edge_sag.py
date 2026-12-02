"""Which edges are only touched by trim faces, and how far does their chord sag?

    python tests/_scratch/trim_edge_sag.py [def]

``_grid_counts`` gives an edge that no grid face owns its own reading, and that
reading is ``_curve_count`` -- a *turning* budget.  An edge that runs 3.4 m and
turns 8.6 deg asks for one cell, and one cell is a single straight chord 64 mm
off the curve.  On a grid face the neighbouring columns hide that; on a trim face
the chord *is* the boundary, so the sag lands in the deviation table as a max.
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
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS
from OCP.TopAbs import TopAbs_FORWARD
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9


def main():
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

    grid = set()
    trim = set()
    for _, _, _, loops, sides in faces:
        if sides:
            for entry in sides.values():
                for key, _ in entry["segs"]:
                    grid.add(key)
        elif sides is None:
            for loop in loops:
                for key, _ in loop:
                    trim.add(key)

    rows = []
    for key in sorted(trim - grid):
        edge = TopoDS.Edge_s(edges.FindKey(key))
        if BRep_Tool.Degenerated_s(edge):
            continue
        curve = BRepAdaptor_Curve(edge)
        a, b = curve.FirstParameter(), curve.LastParameter()
        length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
        ts = np.linspace(a, b, 201)
        pts = np.array([curve.Value(float(t)).Coord() for t in ts])
        chord = pts[-1] - pts[0]
        span = np.linalg.norm(chord)
        if span > 1e-9:
            step = chord / span
            off = pts - pts[0]
            sag = float(np.linalg.norm(off - np.outer(off @ step, step), axis=1).max())
        else:
            sag = float(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum())
        rows.append((sag, key, length, counts.get(key, 0)))

    rows.sort(reverse=True)
    print("%5s %8s %8s %8s" % ("edge", "length", "count", "chord sag mm"))
    for sag, key, length, count in rows[:20]:
        print("%5d %8.1f %8d %8.2f" % (key, length, count, sag))
    print("trim-only edges %d, grid edges %d" % (len(rows), len(grid)))


if __name__ == "__main__":
    main()
