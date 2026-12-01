"""The k ladder with exact row spans and full-height verticals.

construct.ladder shortened verticals by iterating a deferral to a fixed point and
matched MoI on 12 of 24 rungs.  That iteration is what collapses every top to the
lowest row (48.2), so the number is a property of the closure, not of the face.
This file takes the other half -- the exact row spans of line_class.row_spans --
and leaves every vertical full height, to see how much of the ladder is decided
by the spans alone.  Whatever is left over is what the stopping rule has to
explain.

    ./runtime/python.exe tests/_scratch/rung_tops.py
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import first_fit6 as ff6  # noqa: E402
import line_class as lc  # noqa: E402
import row_walk as rw  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
FLOOR, TOP = 1.5, 75.0


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def openings(region):
    outer = ff6.outer_index(region)
    out = []
    for i, ring in enumerate(region):
        if i == outer:
            continue
        p = ring["pts"]
        out.append(dict(ring=i, u0=float(p[:, 0].min()), u1=float(p[:, 0].max()),
                        v0=float(p[:, 1].min()), v1=float(p[:, 1].max()),
                        uc=0.5 * (float(p[:, 0].min()) + float(p[:, 0].max()))))
    return out


def count(boxes, us, rows, tops=None):
    """Full-height verticals, exact row spans, counted without the area limit.

    ``cut_model.build`` drops faces larger than half the plate, which on a
    lightly cut plate deletes real cells; extents.count only drops the outer
    face.  On sparse rungs the difference is the whole ballgame (k=1, k=2).
    """
    tops = tops or dict.fromkeys(us, TOP)
    vertical = [(u, FLOOR, tops[u]) for u in us]
    horizontal = []
    for v in rows:
        here = [(u, FLOOR, tops[u]) for u in us if tops[u] > v]
        horizontal += [(v, a, b) for a, b in lc.row_spans(boxes, here, v)]
    faces = ex.build_all(vertical, horizontal)
    return faces, horizontal


def main():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("  %-3s %4s %5s %5s  %s" % ("k", "MoI", "cells", "rows", "row segments"))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        boxes = openings(region)
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        rows = sorted(75.0 - v for v in e["v"] if 1e-6 < v < 73.5 - 1e-6)
        faces, horiz = count(boxes, us, rows)
        ok = len(faces) == e["cells"]
        hit += 1 if ok else 0
        print("  %-3d %4d %5d %5d  %-6s %s"
              % (k, e["cells"], len(faces), len(rows),
                 "" if ok else "<-- differs",
                 "; ".join("%.1f:%.1f-%.1f" % h for h in horiz) or "-"))
    print("\n  %d of %d rungs" % (hit, len(keys)))


if __name__ == "__main__":
    main()
