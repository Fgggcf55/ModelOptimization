"""Why a trim face ends up with the number of triangles it has.

    python tests/_scratch/trim_edges.py [def] [face ...]

Prints, per requested face: every trim edge on it with its sample count and 3D
length, then the trim mesh's own numbers (boundary points, triangles, tolerance).
A trim face inherits its boundary samples from the faces across each edge, so the
sample counts here explain the density more often than the sag test does.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [21, 24, 29]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

# Which faces each edge touches, and what each of them asked for.
users = {}
for fi, (surf, bounds, rev, loops, sides) in enumerate(faces):
    for loop in loops:
        for key, _ in loop:
            users.setdefault(key, []).append(fi + 1)

for fi in WANT:
    surf, bounds, rev, loops, sides = faces[fi - 1]
    print("== face %d  (%s)" % (fi, "trim" if sides is None else "grid"))
    total = 0
    for loop in loops:
        for key, revd in loop:
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
            length = GCPnts_AbscissaPoint.Length_s(curve)
            n = counts[key]
            total += n - 1
            print("   edge %5d  samples %4d  cells %4d  length %7.3f m  faces %s"
                  % (key, n, n - 1, length, users.get(key)))
    p, t, nm = C._trim_mesh(surf, bounds, rev, loops, samples)
    print("   trim: boundary cells %d -> %d triangles" % (total, len(t)))
