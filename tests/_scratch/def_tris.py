"""Triangle count per definition after a trim-face change.

    python tests/_scratch/def_tris.py [def,...] [angle]

A trim face's density is set by ``_TRIM_SAG`` and ``FB_TRIM_TOL``, which are not
Hull4's alone: every definition with a trim face moves when they do.  This is the
same count the baseline table in §3 of ``11-单会话统筹`` quotes.
"""
import sys
import time

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

DEFS = [int(x) for x in (sys.argv[1] if len(sys.argv) > 1 else "6,7,8,11").split(",")]
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")

for ident in DEFS:
    t0 = time.perf_counter()
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    extras = {}
    counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
    samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}
    total = 0
    for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
        if sides:
            p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)
        elif sides is None:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples, ANGLE)
        else:
            p, t, n = C._plane_mesh(surf, rev, loops, samples)[:3]
        total += len(t)
    print("def %2d  tris %6d  (estimate %d)  %.1f s"
          % (ident, total, est, time.perf_counter() - t0))
