"""How many trim faces does each definition have, and how big are their domains?"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
for ident in [int(x) for x in sys.argv[1:]] or [9, 8, 11]:
    doc, label = cad_source.read_definition(STORE / ("%d.xbf" % ident))
    shape = XCAFDoc_ShapeTool.GetShape_s(label)
    faces, edges = C._faces(shape, tolerant=True)
    counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
    samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
    trims = [(i + 1, f) for i, f in enumerate(faces) if f[4] is None]
    print("def %d: %d faces, %d trim" % (ident, len(faces), len(trims)))
    tot = 0
    for fi, (surf, bounds, rev, loops, sides) in trims[:12]:
        try:
            p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
            print("   face %3d  %4d tris  %d rings  %d bpts" % (fi, len(t), len(loops), sum(len(samples[k]) - 1 for l in loops for k, _ in l) + 1))
            tot += len(t)
        except Exception as e:
            print("   face %3d  FAILED %s" % (fi, e))
    if len(trims) > 12:
        print("   ... %d more" % (len(trims) - 12))
