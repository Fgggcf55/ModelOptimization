"""Triangle count per run kind (grid / pole / trim / plane_cells).

    python tests/_scratch/run_kinds.py <def> [angle]

A regression that shows up as "+22% triangles" with a *lower* cell estimate has
to be changing which runs keep their cells, so this prints the runs themselves.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from collections import Counter
from pathlib import Path

from forgebridge import cad_cells as C, cad_source

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
ident = int(sys.argv[1]) if len(sys.argv) > 1 else 11
angle = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0

b = cad_source.baseline(STORE / ("%d.xbf" % ident),
                        Path("tests/_scratch/_out/base%d.glb" % ident), None,
                        lambda *a, **k: None)
model = list(b["surfaces"].values())[0]
shape = C._read_cached_shape(model)
faces, edges = C._faces(shape, tolerant=True)
dummy_tri = np.zeros((int(b["triangles"]), 3), np.int64)
trace = {}
p, t, n, record = C._tessellate_once(
    shape, faces, edges, None, dummy_tri, 1.0, (angle, 0.0, 35.0), trace
)
runs = record.get("cad_runs") or []
by = Counter()
for run in runs:
    kind = run[0]
    k = kind if isinstance(kind, str) else str(kind)
    by[k] += run[1]
print("faces %d  tris %d  runs %d" % (len(faces), len(t), len(runs)))
for k, v in by.most_common():
    print("  %-12s tris %6d" % (k, v))
