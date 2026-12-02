"""Evaluate one BSpline face along its own parameter lines.

    python tests/_scratch/def5_eval.py 5 39
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent / "app"))
STORE = HERE.parent / "runs/hull4/out/USSnathonjames01assem.glb.cad"


def main():
    from forgebridge import cad_cells
    from forgebridge.cad_source import read_definition, shape_roots

    ident, idx = int(sys.argv[1]), int(sys.argv[2])
    doc, _l = read_definition(STORE / f"{ident}.xbf")
    tool, roots = shape_roots(doc)
    shape = tool.GetShape_s(roots.Value(1))
    faces, edges = cad_cells._faces(shape, tolerant=True)
    surf, bounds, reverse, loops, sides = faces[idx]
    u0, u1, v0, v1 = bounds
    print("bounds u [%.4f %.4f] v [%.4f %.4f]" % (u0, u1, v0, v1))

    def row(u, n=9):
        return np.asarray([surf.Value(u, v0 + (v1 - v0) * i / (n - 1.)).Coord()
                           for i in range(n)])

    us = [0.0, 0.25, 0.5, 0.75, 0.9, 0.95, 0.9626, 0.972, 0.99, 1.0]
    pts = {u: row(u) for u in us}
    for u in us:
        r = pts[u]
        print("u=%.4f  v-row: first %s last %s  span %s" % (
            u, np.round(r[0], 2), np.round(r[-1], 2), np.round(np.ptp(r, 0), 2)))
    # area of the strip between consecutive us, over the full v range
    tot = 0.0
    for a, b in zip(us[:-1], us[1:]):
        n = 200
        left = np.asarray([surf.Value(a, v0 + (v1 - v0) * i / n).Coord() for i in range(n + 1)])
        right = np.asarray([surf.Value(b, v0 + (v1 - v0) * i / n).Coord() for i in range(n + 1)])
        quad = 0.5 * np.linalg.norm(
            np.cross(right[1:] - left[:-1], left[1:] - right[:-1]), axis=1)
        print("  strip u %.4f-%.4f  chord area %9.2f" % (a, b, quad.sum()))
        tot += quad.sum()
    print("sum %.2f" % tot)
    # dense grid area
    n = 400
    U = np.linspace(u0, u1, n + 1)
    prev = None
    area = 0.0
    for u in U:
        r = np.asarray([surf.Value(u, v0 + (v1 - v0) * i / n).Coord() for i in range(n + 1)])
        if prev is not None:
            area += 0.5 * np.linalg.norm(
                np.cross(r[1:] - prev[:-1], prev[1:] - r[:-1]), axis=1).sum()
        prev = r
    print("dense %dx%d grid area %.2f" % (n, n, area))
    return 0


if __name__ == "__main__":
    sys.exit(main())
