"""Read the order the paving cells appear in an exported OBJ.

MoI appends a cell to the mesh as it is finished, so the face order in the file
should be the order the recursion produced them -- a sequence, not just a set.
The part may be re-orientated on export, so the plane's normal is found instead
of assumed.
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")


def read(path):
    verts, faces = [], []
    for line in open(path, encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(t) for t in line.split()[1:4]])
        elif line.startswith("f "):
            faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return np.array(verts), faces


def normal_axis(verts):
    """The coordinate that only takes two values: the plate's thickness."""
    best, out = 1 << 30, 0
    for k in range(3):
        vals = np.round(verts[:, k], 3)
        n = len(np.unique(vals))
        if n < best:
            best, out = n, k
    return out


def cells_on(path, axis, level, tol=1e-3):
    verts, faces = read(path)
    keep = [k for k in range(3) if k != axis]
    order, seen = [], set()
    for f in faces:
        pts = verts[f]
        if np.abs(pts[:, axis] - level).max() > 1e-3:
            continue
        a, b = pts[:, keep[0]], pts[:, keep[1]]
        key = (round(float(a.min()), 2), round(float(a.max()), 2),
               round(float(b.min()), 2), round(float(b.max()), 2))
        if key[1] - key[0] < tol or key[3] - key[2] < tol or key in seen:
            continue
        seen.add(key)
        order.append(key)
    return order


def cells_in_order(path, level=None):
    """Cells of the paved face in file order, boxes normalised to the corner."""
    verts, _ = read(path)
    axis = normal_axis(verts)
    if level is None:
        # the paved face tiles the whole footprint; every other level covers
        # only a part of it, so take the level with the largest covered area
        best, out = -1.0, []
        for lv in np.unique(np.round(verts[:, axis], 3)):
            got = cells_on(path, axis, float(lv))
            if not got:
                continue
            area = sum(abs((q[1] - q[0]) * (q[3] - q[2])) for q in got)
            if area > best + 1e-6 or (abs(area - best) < 1e-6 and len(got) > len(out)):
                best, out = area, got
        return out
    return cells_on(path, axis, level)


def main():
    for path in sys.argv[1:]:
        order = cells_in_order(path)
        if not order:
            print("===== %s: nothing" % path)
            continue
        x0 = min(q[0] for q in order)
        y0 = min(q[2] for q in order)
        print("===== %s   %d cells, file order:" % (path.split("/")[-1], len(order)))
        for i, q in enumerate(order):
            print("  %2d  u %7.2f..%7.2f   v %6.2f..%6.2f"
                  % (i, q[0] - x0, q[1] - x0, q[2] - y0, q[3] - y0))


if __name__ == "__main__":
    main()
