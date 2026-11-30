"""Regression tool: a face plus a cut set must reproduce the reference's cells.

The 04 main plane (425 x 73.5, 24 openings) is the strongest oracle: the
reference keeps 18 cells there, and they turn out to be exactly the faces of
the arrangement of 12 vertical + 4 horizontal segments.  Any candidate rule for
"where does MoI cut" can be stated as a segment list here and judged in a
second, before touching the product code.

    python tests/_scratch/cut_model.py             # the confirmed cut set
    python tests/_scratch/cut_model.py --vertices  # also compare vertex sets

Vertex-exactness additionally needs the same arc sampling as the reference, so
it is reported separately; the cell *shapes* are judged by extent + area.
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from OCP.STEPControl import STEPControl_Reader  # noqa: E402

from forgebridge import cad_cells as cc  # noqa: E402
from planar import Graph  # noqa: E402
from ring_match import plane_rings, simplify  # noqa: E402


def face_loops(index):
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]
    keys = [k for loop in loops for k, _ in loop]
    samples = {k: cc._edge_samples(edges.FindKey(k), 8) for k in keys}
    rings3d = [
        np.vstack([(samples[k][::-1] if rev else samples[k])[:-1] for k, rev in loop])
        for loop in loops
    ]
    return surf, cc._plane_loops(surf, rings3d)


def reference_cells():
    cells = [simplify(r) for r in
             plane_rings("D:/moi_capture/batch_rerun/04_后面板.obj", 1.0, 289.84, 1)]
    for q in cells:
        q[:, 0] += 284.79          # reference frame -> plane UV
        q[:, 1] = 134.37 - q[:, 1]
    # 284.79 / 134.37 are rounded to 1e-2, which leaves a constant (-0.0019,
    # +0.0048) offset against the product's UV.  Any vertex-exact comparison has
    # to remove it, so pin the outer box onto the product's (0..425, 1.5..75).
    pts = np.vstack(cells)
    du = 0.0 - float(pts[:, 0].min())
    dv = 1.5 - float(pts[:, 1].min())
    for q in cells:
        q[:, 0] += du
        q[:, 1] += dv
    return cells


# The cut set the reference implies, read off its own cells.  A segment stops
# where it meets another segment, so the extents are part of the data.
VERTICALS = [
    (56.0, 1.5, 75.0), (110.0, 1.5, 75.0), (124.5, 1.5, 75.0), (144.5, 1.5, 75.0),
    (164.5, 1.5, 75.0), (194.5, 1.5, 55.8), (222.0, 1.5, 75.0), (234.5, 1.5, 75.0),
    (278.0, 1.5, 75.0), (304.5, 1.5, 55.8), (344.5, 1.5, 75.0), (382.0, 1.5, 75.0),
]
HORIZONTALS = [
    (55.8, 164.5, 222.0), (55.8, 234.5, 344.5),
    (15.7, 234.5, 278.0), (15.7, 304.5, 344.5),
]


def build(vertical=VERTICALS, horizontal=HORIZONTALS, index=288):
    surf, (outer, holes, frame) = face_loops(index)
    graph = Graph()
    graph.add_loop(outer)
    for hole in holes:
        graph.add_loop(hole)
    for u, v0, v1 in vertical:
        graph.add_segment((u, v0), (u, v1))
    for v, u0, u1 in horizontal:
        graph.add_segment((u0, v), (u1, v))
    boxes = [(h[:, 0].min() - 1e-6, h[:, 0].max() + 1e-6,
              h[:, 1].min() - 1e-6, h[:, 1].max() + 1e-6) for h in holes]

    def inside_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    faces = [f for f in graph.faces()
             if 1.0 < abs(graph.area(f)) < 0.5 * 425.0 * 73.5 and not inside_hole(f)]
    return graph, faces, holes


def main():
    graph, faces, holes = build()
    ref = reference_cells()
    print("graph: %d nodes, %d segments -> %d cells (reference %d)"
          % (len(graph.points), len(graph.segments), len(faces), len(ref)))

    def box(q):
        return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
                round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))

    ours = {box(f) for f in faces}
    want = {box(q) for q in ref}
    print("cell extents: %d / %d" % (len(ours & want), len(want)))
    if ours - want:
        print("  extra  :", sorted(ours - want))
    if want - ours:
        print("  missing:", sorted(want - ours))
    mine = sorted(abs(graph.area(f)) for f in faces)
    theirs = sorted(abs(0.5 * float(np.dot(q[:, 0], np.roll(q[:, 1], -1))
                                    - np.dot(np.roll(q[:, 0], -1), q[:, 1]))) for q in ref)
    worst = max(abs(a - b) / b for a, b in zip(mine, theirs))
    print("areas: %s" % [round(a) for a in mine])
    print("worst area error %.2f%% (hole arcs are sampled coarser here than in the reference)"
          % (100.0 * worst))
    if "--vertices" in sys.argv:
        def keyset(q):
            return {(round(float(p[0]), 2), round(float(p[1]), 2)) for p in q}
        hit = sum(1 for q in ref
                  if min(len(keyset(q) ^ keyset(f)) for f in faces) == 0)
        print("vertex-exact cells: %d / %d" % (hit, len(ref)))
    print("PASS" if not (ours ^ want) else "FAIL")


if __name__ == "__main__":
    main()
