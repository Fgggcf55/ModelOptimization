"""How long the trim path takes on each definition, per face."""
import sys, time
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
for ident in [int(x) for x in sys.argv[1:]] or [9]:
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    trims = [i for i, f in enumerate(faces) if f[4] is None]
    start = time.time()
    total, refused, worst = 0, 0, (0, 0)
    for i in trims:
        surf, bounds, rev, loops, sides = faces[i]
        t0 = time.time()
        try:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
        except Exception as exc:
            refused += 1
            continue
        spent = time.time() - t0
        total += len(t)
        if spent > worst[0]:
            worst = (spent, i + 1)
    print("def %2d: %3d trim faces, %6d triangles, %.1f s total, slowest face %d at %.2f s%s"
          % (ident, len(trims), total, time.time() - start, worst[1], worst[0],
             "" if not refused else ", %d refused" % refused))
