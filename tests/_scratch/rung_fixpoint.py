"""Twenty-four faces, one fixed point: does the rule reproduce the cell count?

Face 288 gives one number to check against (18 cells).  The k ladder gives
twenty-four, because MoI paved each rung and recorded how many cells came out.
That is enough to test the whole description at once, without any order:

    positions  one line per class a row does not already cut,
    spans      the gap that holds an opening whole (section 44.7),
    extents    a vertical stops at a row that crosses it, a row ends on
               verticals that go through.

Given a rung's own u lines, the spans and extents follow, and the arrangement
gives a cell count.  If that count equals the ladder's, the reference's own
answer is a fixed point of the rule on that face -- twenty-four independent
runs of MoI agreeing with one description, instead of one.

    ./runtime/python.exe tests/_scratch/rung_fixpoint.py
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import line_class as lc  # noqa: E402
import row_walk as rw  # noqa: E402
from planar import Graph  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
EPS = 1e-6
U0, U1, V0, V1 = 0.0, 425.0, 1.5, 75.0


def rows_of(entry):
    return sorted(75.0 - v for v in entry["v"] if 1e-6 < v < 73.5 - 1e-6)


def inner_u(entry):
    return sorted(u for u in entry["u"] if 1.0 < u < 424.0)


def spans_at(v, boxes, us):
    """The stretches of this row: a gap with an opening sitting whole inside it."""
    xs = [U0] + [u for u in us if U0 + EPS < u < U1 - EPS] + [U1]
    out = []
    for a, b in zip(xs, xs[1:]):
        if b - a <= EPS:
            continue
        for o in boxes:
            if o["v0"] + EPS < v < o["v1"] - EPS and \
                    a - EPS <= o["u0"] and o["u1"] <= b + EPS:
                out.append((a, b))
                break
    merged = []
    for a, b in out:
        if merged and abs(a - merged[-1][1]) <= EPS:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def cut_set(boxes, us, rows):
    spans = {v: spans_at(v, boxes, us) for v in rows}
    vertical = []
    for u in us:
        top = V1
        for v in rows:
            for a, b in spans[v]:
                if a + EPS < u < b - EPS:
                    top = min(top, v)
                    break
        vertical.append((u, V0, top))
    horizontal = [(v, a, b) for v in rows for a, b in spans[v]]
    return vertical, horizontal


def cells_of(region, vertical, horizontal):
    graph = Graph()
    for ring in region:
        graph.add_loop(ring["pts"])
    for u, a, b in vertical:
        graph.add_segment((u, a), (u, b))
    for v, a, b in horizontal:
        graph.add_segment((a, v), (b, v))
    boxes = [(p[:, 0].min() - 1e-6, p[:, 0].max() + 1e-6,
              p[:, 1].min() - 1e-6, p[:, 1].max() + 1e-6)
             for p in (r["pts"] for r in region[1:])]

    def inside_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    return [f for f in graph.faces()
            if 1.0 < abs(graph.area(f)) < 0.5 * (U1 - U0) * (V1 - V0)
            and not inside_hole(f)]


def main():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("  %-3s %5s %5s %-30s %s"
          % ("k", "MoI", "ours", "", "spans"))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        boxes = lc.openings(region)
        us = inner_u(e)
        rows = rows_of(e)
        vertical, horizontal = cut_set(boxes, us, rows)
        faces = cells_of(region, vertical, horizontal)
        ok = len(faces) == e["cells"]
        hit += 1 if ok else 0
        desc = "; ".join("v%.1f: %s" % (v, " ".join("%.1f-%.1f" % s for s in sp)
                                         or "--") for v, sp in
                         sorted({v: spans_at(v, boxes, us) for v in rows}.items()))
        print("  %-3d %5d %5d %-30s %s"
              % (k, e["cells"], len(faces), "" if ok else "  <-- differs", desc))
    print("\n  %d of %d rungs: the rule turns the reference's own lines back into "
          "the reference's own cell count" % (hit, len(keys)))


if __name__ == "__main__":
    main()
