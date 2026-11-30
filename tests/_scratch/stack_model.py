"""The traversal the binary actually runs (tessellate2.c:931-1050).

Reading `IwPolyFace::TessellateWithQuads` again, the outer loop is not "pop a
piece, cut it once, push both halves".  It is:

    pop a face off the stack          (LIFO, local_468c-- at 0x3c291f)
    loop:
        read the face's edge list     (vtable +0x60 into local_47c8)
        if the face has fewer than five edges -> give up, pop the next   (946)
        pick the cheapest eligible edge, cut that one face only
        push the *new* fragment, and carry on with the face we came in with

So the face in hand is hollowed out completely before the stack is looked at
again, and whatever it spawned waits in LIFO order.  `arc_recursion.Recursion`
does the opposite: it dives straight into the newest fragment.

The one degree of freedom left is which half stays in hand.  Both are tried.

    python tests/_scratch/stack_model.py 288
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
from replay import line_of, box, ref_boxes, WANT_U, WANT_V  # noqa: E402

MIN_EDGES = 5          # tessellate2.c:946 -- a four-sided face is never cut


def edges_of(region):
    return sum(len(r["pts"]) for r in region)


def order_rows(rows, how):
    if how == "idx":
        return sorted(rows, key=lambda r: (round(r[0], 6), r[1], r[2]))
    if how == "ridx":
        return sorted(rows, key=lambda r: (round(r[0], 6), -r[1], -r[2]))
    if how == "pos":
        return sorted(rows, key=lambda r: (round(r[0], 6), line_of(r)[1]))
    if how == "posdesc":
        return sorted(rows, key=lambda r: (round(r[0], 6), -line_of(r)[1]))
    raise SystemExit("bad tie rule " + how)


def run(keep=1, tie="idx", limit=60, trace=False):
    stack = [ar.load(288)]
    cuts, cells = [], []
    while stack:
        face = stack.pop()
        while True:
            if edges_of(face) < MIN_EDGES:
                cells.append(face)
                break
            rows = ar.candidates(face) if len(face) > 1 else []
            if not rows:
                cells.append(face)
                break
            pick = order_rows(rows, tie)[0]
            cost, ri, i, j, e, span = pick
            m = e["mid"]
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            left, right = pr.split_region(face, m, d)
            if not left or not right:
                cells.append(face)
                break
            cuts.append((m, d, cost))
            if trace:
                ax, pos, _ = line_of(pick)
                print("  %2d %s %8.3f cost %6d  %2d edges -> %d+%d"
                      % (len(cuts), ax, pos, cost, edges_of(face),
                         edges_of(left), edges_of(right)))
            stay, other = (left, right) if keep == 1 else (right, left)
            stack.append(other)
            face = stay
            if len(cuts) >= limit:
                print("  !! limit")
                return cells, cuts
    return cells, cuts


def score(cells, cuts):
    us = sorted({round(float(m[0]), 2) for m, d, _ in cuts if abs(d[0]) < 1e-6})
    vs = sorted({round(float(m[1]), 2) for m, d, _ in cuts if abs(d[1]) < 1e-6})
    hu = sum(1 for w in WANT_U if any(abs(u - w) < 0.06 for u in us))
    hv = sum(1 for w in WANT_V if any(abs(v - w) < 0.06 for v in vs))
    ours = {box(c) for c in cells}
    want = ref_boxes()
    return dict(cells=len(cells), cuts=len(cuts), hu=hu, hv=hv,
                both=len(ours & want), extra=len(ours - want),
                holes=sum(1 for c in cells if len(c) > 1),
                us=us, vs=vs)


def main():
    trace = "--trace" in sys.argv
    print("%-6s %-5s %6s %5s %4s %4s %6s %6s %6s"
          % ("keep", "tie", "cells", "cuts", "u", "v", "boxes", "extra", "holes"))
    for keep in (1, -1):
        for tie in ("idx", "ridx", "pos", "posdesc"):
            cells, cuts = run(keep, tie, trace=False)
            st = score(cells, cuts)
            print("%-6d %-5s %6d %5d %2d/12 %2d/2 %6d %6d %6d"
                  % (keep, tie, st["cells"], st["cuts"], st["hu"], st["hv"],
                     st["both"], st["extra"], st["holes"]))
            if trace:
                print("   u %s" % st["us"])
                print("   v %s" % st["vs"])


if __name__ == "__main__":
    main()
