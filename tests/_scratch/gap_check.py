"""How open is a paved GLB: edge-use histogram, and where the holes sit."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from collections import Counter
from pathlib import Path
from render11 import triangles

def check(path):
    if str(path).endswith(".obj"):
        from mesh_io import read_obj_smooth
        P, _, T = read_obj_smooth(str(path))
    else:
        P, T = triangles(Path(path))
    # weld by rounded position: the exporter may split vertices per normal
    key = np.round(P * 1e6).astype(np.int64)
    uniq, inv = np.unique(key, axis=0, return_inverse=True)
    Q = uniq[inv].reshape(-1, 3) if False else uniq
    tri = inv[T]
    c = Counter()
    for a, b, cc in tri:
        for e in ((a, b), (b, cc), (cc, a)):
            c[tuple(sorted(e))] += 1
    hist = Counter(c.values())
    print("%-22s tris %6d  welded %5d  edge uses %s"
          % (Path(path).name, len(T), len(uniq), dict(sorted(hist.items()))))
    # bounding box of the open edges, to say where the hole is
    bad = [e for e, n in c.items() if n != 2]
    if bad:
        pts = Q[np.array(bad)].reshape(-1, 3)
        print("   open/nonmanifold edges %d  x %.3f..%.3f  y %.3f..%.3f  z %.3f..%.3f"
              % (len(bad), pts[:, 0].min(), pts[:, 0].max(),
                 pts[:, 1].min(), pts[:, 1].max(), pts[:, 2].min(), pts[:, 2].max()))
    return c

for p in sys.argv[1:]:
    check(p)
