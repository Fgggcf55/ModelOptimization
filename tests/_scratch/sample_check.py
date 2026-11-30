"""Does the product's own arc sampling plus the 16 reference cuts give MoI's cells?

`cut_model.py` samples every edge with a fixed 8 points, which is why its
vertex check reads 0/18 even when the shapes match: MoI puts 32 points on the
phi-60 opening and 8 on each 90 degree corner, the product path already does the
same (count = smallest n with arc/n < 0.95 * 12deg), but the scratch tool does
not.

This runs the faces through the product's own `_curve_count` / `_edge_samples`,
intersects the 16 confirmed cut segments, and compares each cell's vertex set
against the reference's.

    ./runtime/python.exe tests/_scratch/sample_check.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from OCP.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402

from forgebridge import cad_cells as cc  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS, reference_cells  # noqa: E402
from planar import Graph  # noqa: E402

ANGLE = 12.0
BUDGET = 40000


def product_sampled_loops(index):
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]
    samples = {}
    for loop in loops:
        for key, _rev in loop:
            if key in samples:
                continue
            edge = TopoDS.Edge_s(edges.FindKey(key))
            curve = BRepAdaptor_Curve(edge)
            n = cc._curve_count(
                curve, curve.FirstParameter(), curve.LastParameter(),
                ANGLE, 0.0, 0.0, BUDGET,
            )
            samples[key] = cc._edge_samples(edges.FindKey(key), n)
    rings3d = [
        np.vstack([(samples[k][::-1] if rev else samples[k])[:-1] for k, rev in loop])
        for loop in loops
    ]
    return surf, cc._plane_loops(surf, rings3d)


def inside(p, ring):
    x, y = p
    hit = False
    n = len(ring)
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            at = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if at > x:
                hit = not hit
    return hit


def area(q):
    return 0.5 * abs(float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                           - np.dot(np.roll(q[:, 0], -1), q[:, 1])))


def main():
    surf, (outer, holes, _frame) = product_sampled_loops(288)
    print("product sampling: outer %d pts, openings %s"
          % (len(outer), [len(h) for h in holes][:6]))

    g = Graph()
    g.add_loop(outer)
    for h in holes:
        g.add_loop(h)
    for u, v0, v1 in VERTICALS:
        g.add_segment((u, v0), (u, v1))
    for v, u0, u1 in HORIZONTALS:
        g.add_segment((u0, v), (u1, v))

    boxes = [(h[:, 0].min() - 1e-6, h[:, 0].max() + 1e-6,
              h[:, 1].min() - 1e-6, h[:, 1].max() + 1e-6) for h in holes]

    def in_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    faces = [f for f in g.faces()
             if 1.0 < abs(g.area(f)) < 20000 and not in_hole(f)]
    print("cells from the 16 cuts: %d" % len(faces))

    ref = reference_cells()
    print("reference cells: %d" % len(ref))

    def bbox(q):
        return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
                round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))

    def vset(q):
        return {(round(float(p[0]), 3), round(float(p[1]), 3)) for p in q}

    mine = {bbox(f): f for f in faces}
    want = {bbox(q): q for q in ref}
    print("bbox matched: %d / %d" % (len(set(mine) & set(want)), len(want)))

    exact = 0
    print("\n%-26s %5s %5s %8s" % ("cell (extent)", "ref#", "our#", "verdict"))
    for key in sorted(set(want) & set(mine)):
        a, b = want[key], mine[key]
        va, vb = vset(a), vset(b)
        same = va == vb
        exact += same
        print("%-26s %5d %5d %8s   (only ref %d, only ours %d)"
              % (str(key), len(a), len(b), "EXACT" if same else "diff",
                 len(va - vb), len(vb - va)))
    missing = sorted(set(want) - set(mine))
    extra = sorted(set(mine) - set(want))
    if missing:
        print("missing cells:", missing)
    if extra:
        print("extra cells  :", extra)
    print("\nvertex-exact cells: %d / %d" % (exact, len(want)))


if __name__ == "__main__":
    main()
