"""Recursion with MoI's generation penalty.

`tessellate2.c` scores an edge with

    cost = trunc((len(prev) + len(this) + len(next)) / 3 * 30 / tol)
           + angle(start) + angle(end) + 1000 * generation

where `generation` is inherited, not geometric: every edge a cut creates gets

    generation(new) = generation(source) + 1                 (line 4479, 4779)

and the source is the edge the cut left.  Our prototypes so far either used
only whole original edges (no generation) or admitted every piece (runaway
bisection).  The real rule is neither -- cutting is allowed anywhere, it just
costs 1000 more per generation, which is the same order as the geometric term
(the flat sides of the row-B openings come out at ~2830).

The cut's own edges also take generation(source) + 1, and the halves of a split
edge do too (line 4772-4779), so a single cut raises four edges by one step.

    python tests/_scratch/gen_recursion.py 288
    python tests/_scratch/gen_recursion.py 288 --trace
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402
from primal_recursion import area, cross2, load, pen, split_region, turn_at  # noqa: E402

TOL = 0.0625
SCALE = 30.0 / TOL
STEP = 1000.0            # the generation multiplier, tessellate2.c:1207


def tagged(index):
    """Load, with a generation counter on every segment (0 = as imported)."""
    region = load(index)
    for ring in region:
        ring["org"] = [None if o is None else tuple(o) + (0,)
                       for o in ring["org"]]
    return region


def generations(ring):
    """(generation, is_whole_edge) per segment.

    A segment with no parent is a cut: it belongs to this cut's generation,
    which the caller passes in.  A segment that is only *part* of its parent
    edge was split by a cut and is one generation further down.
    """
    pts = ring["pts"]
    n = len(pts)
    gens, whole = [], []
    for i in range(n):
        o = ring["org"][i]
        a, b = pts[i], pts[(i + 1) % n]
        piece = float(math.hypot(*(b - a)))
        if o is None:
            gens.append(None)                      # filled in by the caller
            whole.append(False)
            continue
        full = float(math.hypot(o[3][0] - o[2][0], o[3][1] - o[2][1]))
        gens.append(int(o[5]) if abs(full - piece) < 1e-7 else int(o[5]) + 1)
        whole.append(abs(full - piece) < 1e-7)
    return gens, whole


def candidates(region, cut_gen):
    """Every edge, with the generation penalty; None generation means a cut edge."""
    rows = []
    for ri, ring in enumerate(region):
        pts = ring["pts"]
        n = len(pts)
        spans = [float(math.hypot(*(pts[(i + 1) % n] - pts[i]))) for i in range(n)]
        gens, _ = generations(ring)
        gens = [cut_gen if g is None else g for g in gens]
        turns = [turn_at(pts[i - 1], pts[i], pts[(i + 1) % n]) for i in range(n)]
        for i in range(n):
            if spans[i] < 0.2:
                continue
            a, b = pts[i], pts[(i + 1) % n]
            d = b - a
            if abs(d[0]) > 1e-7 and abs(d[1]) > 1e-7:
                continue
            cost = (spans[i - 1] + spans[i] + spans[(i + 1) % n]) / 3.0 * SCALE
            cost += pen(turns[i]) + pen(turns[(i + 1) % n])
            cost += STEP * gens[i]
            e = d / spans[i]
            rows.append((cost, ri, i, np.array([-e[1], e[0]]), 0.5 * (a + b),
                         spans[i], gens[i]))
    return rows


class Recursion:
    def __init__(self, region, trace=False):
        self.region = region
        self.cuts = []
        self.trace = trace
        self.cells = []
        self.cut_gen = 1

    def run(self, limit=200):
        stack = [self.region]
        while stack:
            region = stack.pop()
            rows = candidates(region, self.cut_gen) if len(region) > 1 else []
            if not rows:
                self.cells.append(region)
                continue
            rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
            cost, ri, i, d, m, length, gen = rows[0]
            left, right = split_region(region, m, d)
            self.cut_gen = gen + 1
            self.cuts.append((m, d, length, cost, gen))
            if self.trace:
                print("  %2d gen %d (%7.2f,%6.2f) len %6.2f cost %6d  %d rings -> %d+%d"
                      % (len(self.cuts), gen, m[0], m[1], length, cost, len(region),
                         len(left), len(right)))
            if not left or not right:
                print("  !! degenerate split")
                self.cells.append(region)
                continue
            stack.append(left)
            stack.append(right)
            if len(self.cuts) >= limit:
                print("  !! limit")
                break
        return self.cells


def report(cells, cuts):
    print("cells %d   cuts %d   (reference 18 cells / 16 cuts)" % (len(cells), len(cuts)))
    us = sorted({round(float(m[0]), 2) for m, d, _, _, _ in cuts if abs(d[0]) < 1e-6})
    vs = sorted({round(float(m[1]), 2) for m, d, _, _, _ in cuts if abs(d[1]) < 1e-6})
    want_u = sorted(u for u, _, _ in VERTICALS)
    want_v = sorted({v for v, _, _ in HORIZONTALS})
    print("  u    %s" % us)
    print("  ref  %s" % want_u)
    print("  v    %s" % vs)
    print("  ref  %s" % want_v)
    hit = sum(1 for u in us if any(abs(u - w) < 0.06 for w in want_u))
    miss = [round(w, 1) for w in want_u if not any(abs(w - u) < 0.06 for u in us)]
    hitv = sum(1 for v in vs if any(abs(v - w) < 0.06 for w in want_v))
    missv = [round(w, 1) for w in want_v if not any(abs(w - v) < 0.06 for v in vs)]
    print("  u hit %d/%d missed %s ; v hit %d/%d missed %s"
          % (hit, len(want_u), miss, hitv, len(want_v), missv))


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    region = tagged(index)
    print("face %d: %d rings, %d edges" % (index, len(region),
                                           sum(len(r["pts"]) for r in region)))
    rec = Recursion(region, trace="--trace" in sys.argv)
    cells = rec.run()
    report(cells, rec.cuts)


if __name__ == "__main__":
    main()
