"""How many cells close onto the point at each end of the hull.

    python tests/_scratch/pole_probe.py [glb ...]

Where a surface runs out to a point, every cell that reaches it shares the same
vertex; the number of distinct neighbours around that vertex is the ring size,
and that is what decides whether the cap reads as a coarse fan or a fine one.
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from mesh_io import read_glb_smooth, read_obj_smooth

FILES = sys.argv[1:] or ["tests/_scratch/_out/h4_p90.glb"]
AXIS = 2


def weld(P, T):
    key = np.round(P, 6)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.ravel()
    return P[first], inv[T.reshape(-1)].reshape(-1, 3)


def at_pole(P, T, k):
    v = np.nonzero((T == k).any(axis=1))[0]
    if not len(v):
        return 0, 0
    nb = np.unique(T[v])
    return len(v), len(nb[nb != k])


for f in FILES:
    P, _, T = (read_glb_smooth(f) if f.endswith(".glb") else read_obj_smooth(f))
    P, T = weld(P, T)
    for name, k in (("bow  ", int(np.argmin(P[:, AXIS]))), ("stern", int(np.argmax(P[:, AXIS])))):
        ntri, nring = at_pole(P, T, k)
        print("%-20s %s  pole at %s  tris %4d  ring %3d"
              % (Path(f).name, name, np.round(P[k], 3), ntri, nring))
