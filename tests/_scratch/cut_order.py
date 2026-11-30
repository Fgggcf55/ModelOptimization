"""Cut candidates are perpendiculars from edge midpoints; test the cost order.

The 16 cuts the reference uses on the 04 main plane are all of one kind: a line
through the midpoint of an axis-aligned edge, perpendicular to it, extended until
it hits the face's other geometry.  Enumerating that family over the face gives
25 vertical + 4 horizontal candidates, a superset that contains all 16.

What is left is the choice.  `TessellateWithQuads` scores a candidate by the
three consecutive edge lengths around it, so short edges (the openings' own
edges) come first.  This tool inserts the candidates in that order and prints,
after each one, how many cells exist and how many openings are still unsplit.
If the reference's 16 are exactly "the prefix that splits every opening", the
rule is settled.

    python tests/_scratch/cut_order.py 288
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from OCP.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402

from forgebridge import cad_cells as cc  # noqa: E402
from planar import Graph  # noqa: E402

TOL = 0.0625
SCALE = 30.0 / TOL


def load(index):
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]
    rings = []
    for loop in loops:
        pts = []
        for key, rev in loop:
            e = edges.FindKey(key)
            c = BRepAdaptor_Curve(TopoDS.Edge_s(e))
            a = cc._plane_uv(surf, np.array([c.Value(c.FirstParameter()).Coord()]))[0]
            b = cc._plane_uv(surf, np.array([c.Value(c.LastParameter()).Coord()]))[0]
            if rev:
                a, b = b, a
            pts.append((a, b))
        rings.append(pts)
    return surf, rings


def candidates(surf, rings):
    """(cost, kind, coord, origin) for every perpendicular-from-a-midpoint."""
    out = {}
    for no, chain in enumerate(rings):
        n = len(chain)
        lens = [float(np.hypot(*(np.array(b) - np.array(a)))) for a, b in chain]
        for i, (a, b) in enumerate(chain):
            mid = 0.5 * (np.array(a) + np.array(b))
            d = np.array(b) - np.array(a)
            span = (lens[(i - 1) % n] + lens[i] + lens[(i + 1) % n]) / 3.0
            if abs(d[1]) < 1e-6:
                key = ("u", round(float(mid[0]), 3))
            elif abs(d[0]) < 1e-6:
                key = ("v", round(float(mid[1]), 3))
            else:
                continue
            if key not in out or span < out[key][0]:
                out[key] = (span * SCALE, no, lens[i])
    return out


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    surf, rings = load(index)
    outer = np.array([a for a, _ in rings[0]], dtype=float)
    lo, hi = outer.min(axis=0) - 1e-6, outer.max(axis=0) + 1e-6
    holes = [np.array([a for a, _ in r], dtype=float) for r in rings[1:]]
    cands = candidates(surf, rings)
    print("face %d: %d loops, %d candidates" % (index, len(rings), len(cands)))

    graph = Graph()
    graph.add_loop(np.array([a for a, _ in rings[0]], dtype=float))
    for h in holes:
        graph.add_loop(h)
    boxes = [(h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()) for h in holes]

    def split_flags():
        return [False] * len(boxes)

    def cut_holes(kind, coord):
        hit = [False] * len(boxes)
        for i, (x0, x1, y0, y1) in enumerate(boxes):
            if kind == "u":
                hit[i] = x0 + 1e-6 < coord < x1 - 1e-6
            else:
                hit[i] = y0 + 1e-6 < coord < y1 - 1e-6
        return hit

    order = sorted(cands.items(), key=lambda kv: (kv[1][0], kv[0][0], kv[0][1]))
    done = split_flags()
    print("  %-6s %-8s %8s  %5s  %s" % ("kind", "coord", "cost", "cells", "holes split"))
    applied = []
    for (kind, coord), (cost, no, elen) in order:
        if kind == "u":
            graph.add_segment((coord, lo[1]), (coord, hi[1]))
        else:
            graph.add_segment((lo[0], coord), (hi[0], coord))
        applied.append((kind, coord))
        hit = cut_holes(kind, coord)
        done = [d or h for d, h in zip(done, hit)]
        cells = len([f for f in graph.faces() if abs(graph.area(f)) > 1.0])
        print("  %-6s %-8.2f %8.0f  %5d  %d/%d  edge %.3f"
              % (kind, coord, cost, cells, sum(done), len(done), elen))
        if all(done):
            print("  -> every opening split after %d cuts, %d cells" % (len(applied), cells))
            print("     cuts:", [(k, round(c, 2)) for k, c in applied])
            return
    print("  never split every opening")


main()
