"""Who puts a shared edge 18 um off face 14's own surface at 35 degrees.

    python tests/_scratch/_diag35.py [def] [angle] [face]

Prints, for the named face, every side's cells / segment keys / ``follow`` /
``breaks``, then the worst distance from each segment's *samples* to the face's
surface (``_surface_deviation``), plus the same for the neighbouring faces that
share those keys.  ``ISO_FIT`` is 1e-2 m, so anything over 10 um is the refusal.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 35.0
WANT = int(sys.argv[3]) if len(sys.argv) > 3 else 14

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k))
           for k, n in counts.items()}

print("angle %.1f  ISO_FIT %.1e  counts %d  extras %d"
      % (ANGLE, C.ISO_FIT, len(counts), len(extras)))


def four(sides):
    return [sides[k] for k in range(4)] if isinstance(sides, dict) else list(sides)


# Which faces read each key.
use = {}
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    for entry in four(sides):
        for key, _inv in entry.get("segs") or []:
            use.setdefault(key, []).append(i + 1)

for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides or (i + 1) != WANT:
        continue
    sq = four(sides)
    print("\n=== face %d  grid %dx%d  type %d"
          % (i + 1, sq[2]["cells"], sq[0]["cells"], int(surf.GetType())))
    for k, entry in enumerate(sq):
        print("  side %d cells=%d pole=%s follow=%s breaks=%s segs=%d"
              % (k, entry["cells"], entry.get("pole"), entry.get("follow"),
                 None if entry.get("breaks") is None else len(entry["breaks"]),
                 len(entry.get("segs") or [])))
        for key, inv in entry.get("segs") or []:
            arr = np.asarray(samples[key], dtype=float)
            dev = [C._surface_deviation(surf, [p]) for p in arr]
            dev = np.asarray(dev, dtype=float)
            j = int(np.argmax(dev))
            print("     key=%-4d count=%-3d extras=%-5s samples=%-4d "
                  "faces=%s  worst=%.3e at %d/%d"
                  % (key, counts[key], extras.get(key) is not None, len(arr),
                     use.get(key), dev[j], j + 1, len(arr)))
            # Same question asked of every other face that reads this key.
            for other in use.get(key, []):
                if other == i + 1:
                    continue
                os_ = faces[other - 1][0]
                d2 = max(C._surface_deviation(os_, [p]) for p in arr)
                print("       face %-2d reads it too: worst %.3e" % (other, d2))
