"""If face 21's shared edges carried MoI's point count, what would the face come out at?

The face is paved by `_trim_mesh`, whose interior is BRepMesh's: the boundary is the
only thing we hand it.  Our two u-running sides carry 28 and 33 samples (from
`_grid_counts`), MoI's chains carry about 13.  This caps those edges at a list of
counts and calls `_trim_mesh` directly, so the cost of the density is measured
without changing any product path.

    python tests/_scratch/_trim_cap.py [def] [angle] [face,...] [cap,cap,...]
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2] if len(sys.argv) > 2 else 12.0)
FACES = [int(x) for x in (sys.argv[3] if len(sys.argv) > 3 else "21,29").split(",")]
CAPS = [int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else "13,16,20,24,28").split(",")]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
extras = {}
counts, estimate = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)

for face in FACES:
    index = face - 1
    surf, bounds, reverse, loops, sides = faces[index]
    keys = [key for loop in loops for key, _ in loop]
    base = {key: counts[key] for key in keys}
    print("face %d edges %s counts %s" % (face, keys, base))
    for cap in [None] + CAPS:
        samples = {}
        for key in counts:
            n = counts[key] if cap is None else min(counts[key], cap)
            samples[key] = C._edge_samples(edges.FindKey(key), n, extras.get(key))
        try:
            p, t, _ = C._trim_mesh(surf, bounds, reverse, loops, samples, ANGLE)
        except C.CAD_CANDIDATE_ERRORS as exc:
            print("   cap %-4s refused: %s" % (cap, exc))
            continue
        print("   cap %-4s -> %4d vertices %4d triangles" % (cap, len(p), len(t)))
