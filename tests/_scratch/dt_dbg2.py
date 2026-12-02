"""Step through the hand Delaunay on a cocircular ring and watch it break."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from forgebridge import cad_cells as C

n = int(sys.argv[1]) if len(sys.argv) > 1 else 12
pts = np.stack([np.cos(np.linspace(0, 2 * np.pi, n, endpoint=False)),
                np.sin(np.linspace(0, 2 * np.pi, n, endpoint=False))], 1)
count = len(pts)
lo, hi = pts.min(0), pts.max(0)
middle = (lo + hi) * 0.5
radius = 8.0 * float(np.max(hi - lo)) + 1.0
cloud = np.vstack([pts, [[middle[0] - 2 * radius, middle[1] - radius],
                         [middle[0] + 2 * radius, middle[1] - radius],
                         [middle[0], middle[1] + 2 * radius]]])
tri = np.array([[count, count + 1, count + 2]], dtype=np.int64)
for index in range(count):
    p = pts[index]
    a, b, c = cloud[tri[:, 0]], cloud[tri[:, 1]], cloud[tri[:, 2]]
    ax, ay, bx, by, cx, cy = a[:, 0], a[:, 1], b[:, 0], b[:, 1], c[:, 0], c[:, 1]
    det = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    flat = np.abs(det) < 1e-30
    safe = np.where(flat, 1.0, det)
    aa, bb, cc = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    cu = (aa * (by - cy) + bb * (cy - ay) + cc * (ay - by)) / safe
    cv = (aa * (cx - bx) + bb * (ax - cx) + cc * (bx - ax)) / safe
    reach = (ax - cu) ** 2 + (ay - cv) ** 2
    bad = ((p[0] - cu) ** 2 + (p[1] - cv) ** 2) <= reach
    bad &= ~flat
    cell = tri[bad]
    edges = np.vstack([cell[:, [0, 1]], cell[:, [1, 2]], cell[:, [2, 0]]])
    forward = set((edges[:, 0] * (count + 3) + edges[:, 1]).tolist())
    back = edges[:, 1] * (count + 3) + edges[:, 0]
    shore = edges[[k not in forward for k in back.tolist()]]
    fresh = np.column_stack([shore, np.full(len(shore), index)])
    tri = np.vstack([tri[~bad], fresh]) if len(shore) else tri[~bad]
    # consistency: every triangle CCW and each edge used at most twice
    a, b, c = cloud[tri[:, 0]], cloud[tri[:, 1]], cloud[tri[:, 2]]
    signed = 0.5 * ((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1])
                    - (c[:, 0] - a[:, 0]) * (b[:, 1] - a[:, 1]))
    e = np.vstack([tri[:, [0, 1]], tri[:, [1, 2]], tri[:, [2, 0]]])
    keys = e[:, 0] * (count + 3) + e[:, 1]
    dup = len(keys) - len(set(keys.tolist()))
    print("in %2d: bad %3d shore %3d -> tris %3d  ccw %s  dup-directed %d  area %.3f"
          % (index, int(bad.sum()), len(shore), len(tri), bool((signed > 0).all()),
             dup, signed.sum()))
