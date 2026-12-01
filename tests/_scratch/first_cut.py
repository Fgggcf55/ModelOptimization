"""Which of the tied first cuts can lead to the reference?

Section 56 left exactly one degree of freedom standing: at each face the
recursion takes a *minimum-score* edge, and among the ties it takes whichever
comes first in the face's edge array.  On face 288 the minimum is shared by 48
candidates, so the first nine guesses at that order all failed for the same
uninteresting reason -- they guessed a different member of the same tie.

This asks the question the other way round.  Force each tied candidate to be the
first cut, run the rest of the recursion greedily, and see which first cuts can
*end* at the reference at all.  If only a few can, the tie-break is pinned down
to those, and the rule behind it becomes visible; if none can, cheapest-first is
dead for a reason that has nothing to do with ties.

    ./runtime/python.exe tests/_scratch/first_cut.py
"""

import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar      # noqa: E402
import replay as rp             # noqa: E402


def line_of(edge):
    d = edge["nrm"] / max(float(np.hypot(*edge["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(edge["mid"][0])
    if abs(d[1]) < 1e-6:
        return "H", float(edge["mid"][1])
    return "?", float("nan")


def greedy(region, limit=200):
    cells, stack, cuts = [], [region], 0
    while stack:
        face = stack.pop()
        rows = ar.candidates(face) if len(face) > 1 else []
        if not rows or cuts >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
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
    region = ar.load(288)
    want = rp.ref_boxes()
    rows = ar.candidates(region)
    low = min(r[0] for r in rows)
    tied = [r for r in rows if abs(r[0] - low) < 1e-6]
    print("candidates %d, minimum %.2f shared by %d" % (len(rows), low, len(tied)))

    # collapse the tied list to distinct lines: the same line can be offered by
    # several rings, and it is the line, not the ring, that gets cut
    seen, lines = set(), []
    for r in tied:
        a, p = line_of(r[4])
        key = (a, round(p, 2))
        if a == "?" or key in seen:
            continue
        seen.add(key)
        lines.append((key, r))
    print("distinct tied lines: %d" % len(lines))

    print("%-3s %-6s %6s %8s %6s %6s" % ("#", "line", "cells", "boxes", "extra", "miss"))
    winners = []
    for n, ((axis, pos), r) in enumerate(lines, 1):
        e = r[4]
        m = e["mid"]
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        left, right = ar.split_region(region, m, d)
        if not left or not right:
            print("%-3d %-6s  degenerate" % (n, "%s %.2f" % (axis, pos)))
            continue
        cells = greedy(left) + greedy(right)
        ours = {rp.box(c) for c in cells}
        hit = len(ours & want)
        print("%-3d %-6s %6d %8d %6d %6d"
              % (n, "%s %.1f" % (axis, pos), len(cells), hit, len(ours - want), len(want - ours)))
        if hit > 3:
            winners.append((hit, axis, pos, len(cells), n))

    print()
    if winners:
        for hit, axis, pos, cells, n in sorted(winners, reverse=True):
            print("first cut %s %.1f (#%d) reaches %d/18 with %d cells"
                  % (axis, pos, n, hit, cells))
    else:
        print("no tied first cut leads past 3/18: the loss is not in the tie")


if __name__ == "__main__":
    main()
