"""Does the reference come out of a wider edge set than the one we offer?

`tessellate2.c:1101` scans `GetEdges(face)` -- *every* edge of every loop of the
face.  `arc_recursion.candidates` then narrows that set with two filters that no
line of the dump asks for:

    if abs(span - e["len"]) > tol: continue     -- a piece of an edge is not the edge
    if e["len"] < 0.2: continue                 -- ignore hairlines

Both were added to make the candidate list manageable.  If MoI keeps the pieces,
then a piece's midpoint is a legal place to cut, which is a different line from
the whole edge's midpoint -- and that alone would explain why five of the
reference's fourteen cuts are not the cheapest candidate of their face (§54.3)
and why no tie-break reproduces the plate (§56.2).

So this runs the same recursion over four edge sets:

    whole   the filters above (what we have been using)
    pieces  keep pieces, drop hairlines
    short   keep hairlines, drop pieces
    all     keep everything

and prints cells + extents against the reference, and the ladder score.

    ./runtime/python.exe tests/_scratch/edge_sets.py [--ladder]
"""

import argparse
import json
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar      # noqa: E402
import replay as rp             # noqa: E402
import row_walk as rw           # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
SCALE = getattr(ar, "SCALE", 1000.0)


def pen(deg):
    return ar.pen(deg)


def candidates(region, edges):
    """`arc_recursion.candidates`, with the two unasked-for filters on a switch."""
    rows = []
    for ri, ring in enumerate(region):
        rs = ar.runs(ring)
        if not rs:
            continue
        n = len(ring["pts"])
        for k, (i, j, e, span, cuttable) in enumerate(rs):
            if not cuttable:
                continue
            if edges in ("whole", "short") and abs(span - e["len"]) > 1e-6 * max(1.0, e["len"]):
                continue
            if edges in ("whole", "pieces") and e["len"] < 0.2:
                continue
            prev = rs[k - 1]
            nxt = rs[(k + 1) % len(rs)]
            cost = (prev[2]["len"] + e["len"] + nxt[2]["len"]) / 3.0 * SCALE
            part = cost
            pa = pen(ar.turn_at(ring["pts"][(i - 1) % n], ring["pts"][i],
                                ring["pts"][(i + 1) % n]))
            pb = pen(ar.turn_at(ring["pts"][(j - 1) % n], ring["pts"][j],
                                ring["pts"][(j + 1) % n]))
            cost += pa + pb
            rows.append((float(int(part) + int(pa) + int(pb)), ri, i, j, e, span))
            for mid, nrm, half in ar.closed_axes(e):
                rows.append((0.0, ri, i, j,
                             {"mid": mid, "nrm": nrm, "len": half, "line": False}, span))
    return rows


def key(row, tie):
    cost, ri, i, j, e, span = row
    m = e["mid"]
    if tie == "ring":
        return (round(cost, 6), ri, i)
    if tie == "u":
        return (round(cost, 6), round(float(m[0]), 4), ri, i)
    if tie == "v":
        return (round(cost, 6), round(float(m[1]), 4), ri, i)
    raise ValueError(tie)


def run(region, edges, tie, limit=400):
    cells, stack, cuts = [], [region], 0
    while stack:
        face = stack.pop()
        rows = candidates(face, edges) if len(face) > 1 else []
        if not rows or cuts >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda r: key(r, tie))
        cost, ri, i, j, e, span = rows[0]
        m = e["mid"]
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        left, right = ar.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        cuts += 1
        stack.extend([left, right])
    return cells


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ladder", action="store_true")
    args = p.parse_args()

    want = rp.ref_boxes()
    region = ar.load(288)
    data = []
    if args.ladder:
        raw = json.load(open(LADDER, encoding="utf-8"))
        data = [(int(k[2:]), raw[k]["cells"]) for k in
                sorted((k for k in raw if k[2:].isdigit()), key=lambda s: int(s[2:]))]

    print("288: %d reference cells" % len(want))
    print("%-7s %-5s %6s %8s %6s %6s %6s" % ("edges", "tie", "cells", "boxes", "extra", "miss", "rungs"))
    best = None
    for edges in ("whole", "pieces", "short", "all"):
        for tie in ("ring", "u", "v"):
            cells = run(region, edges, tie)
            ours = {rp.box(c) for c in cells}
            hit = 0
            if data:
                for k, w in data:
                    if len(run(rw.first_k(region, k), edges, tie)) == w:
                        hit += 1
            print("%-7s %-5s %6d %8d %6d %6d %6s"
                  % (edges, tie, len(cells), len(ours & want), len(ours - want),
                     len(want - ours), "%d/%d" % (hit, len(data)) if data else "-"))
            if best is None or len(ours & want) > best[0]:
                best = (len(ours & want), edges, tie, len(cells))
    print("\nbest: %d/18 boxes  edges=%s tie=%s cells=%d" % (best[0], best[1], best[2], best[3]))


if __name__ == "__main__":
    main()
