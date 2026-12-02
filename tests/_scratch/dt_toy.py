"""Toy cases for the hand Delaunay: squares, a lattice, a circle."""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
import numpy as np
from forgebridge import cad_cells as C


def report(name, pts):
    pts = np.asarray(pts, float)
    tri = C._delaunay(pts)
    area = 0.5 * np.sum(np.abs(np.cross(
        pts[tri[:, 1]] - pts[tri[:, 0]], pts[tri[:, 2]] - pts[tri[:, 0]])))
    hull = 0.0
    p = np.asarray(pts, float)
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        hull += a[0] * b[1] - b[0] * a[1]
    print("%-22s %3d pts -> %3d tris  area %.4f (polygon %.4f)"
          % (name, len(pts), len(tri), area, abs(hull) / 2))
    return tri


report("square", [[0, 0], [1, 0], [1, 1], [0, 1]])
report("square+centre", [[0, 0], [1, 0], [1, 1], [0, 1], [0.5, 0.5]])
report("unit square ring 8", [[0, 0], [0.5, 0], [1, 0], [1, 0.5], [1, 1],
                              [0.5, 1], [0, 1], [0, 0.5]])
g = np.stack(np.meshgrid(np.linspace(0, 1, 5), np.linspace(0, 1, 5)), -1).reshape(-1, 2)
report("5x5 lattice", g)
report("4x4 lattice + jitter", g[::2] + 0.01)
rng = np.random.RandomState(7)
circle = np.stack([np.cos(np.linspace(0, 2 * np.pi, 40, endpoint=False)),
                   np.sin(np.linspace(0, 2 * np.pi, 40, endpoint=False))], 1)
report("circle 40", circle)
report("circle 40 + centre", np.vstack([circle, [[0, 0]]]))
