"""Triangles whose winding points inward, and where they are."""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from render11 import triangles

for path in sys.argv[1:]:
    P, T = triangles(Path(path))
    A, B, C = P[T[:, 0]], P[T[:, 1]], P[T[:, 2]]
    n = np.cross(B - A, C - A)
    area = np.linalg.norm(n, axis=1) / 2.0
    mid = (A + B + C) / 3.0
    # The hull runs along x; radial is (y, z) about the part's own centroid line.
    cy, cz = mid[:, 1].mean(), mid[:, 2].mean()
    rad = np.stack([np.zeros(len(mid)), mid[:, 1] - cy, mid[:, 2] - cz], axis=1)
    rad /= np.maximum(np.linalg.norm(rad, axis=1, keepdims=True), 1e-9)
    out = (n * rad).sum(1) < 0
    print("%-16s tris %6d  inward %5d (%.2f%%)" % (Path(path).name, len(T), out.sum(),
                                                   100.0 * out.sum() / len(T)))
    if out.any():
        m = mid[out]
        print("   inward bbox x %.0f..%.0f  y %.0f..%.0f  z %.0f..%.0f  area %.1f"
              % (m[:, 0].min(), m[:, 0].max(), m[:, 1].min(), m[:, 1].max(),
                 m[:, 2].min(), m[:, 2].max(), area[out].sum()))
