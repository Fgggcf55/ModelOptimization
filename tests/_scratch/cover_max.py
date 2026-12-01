"""Is MoI's vertical set a maximum-coverage solution?  No MoI needed.

63.7 left one open question and one cheap way to attack it.  Read the final face
as a set-cover problem:

  * every opening must be "handled" -- either a vertical passes through it, or a
    row closes the column it sits in (section 61);
  * a vertical can only be cut at some present opening's edge midpoint (section
    62, 14/14), and section 63's prefixes show every vertical belongs to exactly
    one opening, with no exceptions in 24 prefixes;
  * so a vertical is a *set*: the openings whose u-span contains that midpoint.

Then "fewest verticals that leave the fewest openings for the rows to close" is
a real objective, and it can be computed exactly.  For each prefix this compares
MoI's own choice with the optimum of the same size:

    coverage(MoI)  = openings crossed by MoI's verticals
    max(m)         = best coverage achievable with m verticals at midpoints
    how many sets reach max(m), and is MoI's one of them?

    ./runtime/python.exe tests/_scratch/cover_max.py
"""
import itertools
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar     # noqa: E402
import line_class as lc        # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
TOL = 0.06


def candidates(boxes):
    """Every opening's midpoint -> the openings it cuts through."""
    out = {}
    for o in boxes:
        m = round(0.5 * (o["u0"] + o["u1"]), 1)
        out[m] = [i for i, p in enumerate(boxes)
                  if p["u0"] + TOL < m < p["u1"] - TOL]
    return out


def cover(mids, cand):
    hit = set()
    for m in mids:
        hit.update(cand[m])
    return hit


def best(k, cand, m, cap=400000):
    """Exact: max openings covered by m midpoints, plus how many sets reach it."""
    keys = sorted(cand)
    masks = {u: sum(1 << i for i in cand[u]) for u in keys}
    order = sorted(keys, key=lambda u: -bin(masks[u]).count("1"))
    best_n, count, example = -1, 0, None
    seen = 0
    for combo in itertools.combinations(order, m):
        seen += 1
        if seen > cap:
            return None, None, "capped"
        hit = 0
        for u in combo:
            hit |= masks[u]
        n = bin(hit).count("1")
        if n > best_n:
            best_n, count, example = n, 1, combo
        elif n == best_n:
            count += 1
    return best_n, count, example


def main():
    boxes = lc.openings(ar.load(288))
    cand = candidates(boxes)
    ladder = json.load(open(LADDER, encoding="utf-8"))

    print("%-6s %6s %8s %10s %8s  %s"
          % ("prefix", "cells", "verticals", "coverage", "max", "MoI among optima?"))
    for k in (1, 2, 3, 5, 7, 10, 15, 17, 20, 21, 22, 23, 24):
        got = ladder.get("k_%02d" % k)
        if not got:
            continue
        sub = boxes[:k]
        mids_moi = [round(x, 1) for x in got["u"] if 0.0 < x < 425.0]
        sub_cand = candidates(sub)
        bad = [m for m in mids_moi if m not in sub_cand]
        cover_moi = cover(mids_moi, {m: sub_cand[m] for m in mids_moi})
        n_max, count, _ = best(k, sub_cand, len(mids_moi))
        flag = "?"
        if n_max is not None:
            flag = ("yes" if len(cover_moi) == n_max else "NO") + \
                   "  (%d sets reach max)" % count
        print("%-6d %6d %8d %10d %8s  %s%s"
              % (k, got["cells"], len(mids_moi), len(cover_moi),
                 "-" if n_max is None else n_max, flag,
                 "  !! mid not in prefix: %s" % bad if bad else ""))


if __name__ == "__main__":
    main()


def max_only(cand, m):
    """Same question, but only the number -- the count of optima is too big here."""
    keys = sorted(cand)
    masks = [sum(1 << i for i in cand[u]) for u in keys]
    best_n = -1
    for combo in itertools.combinations(masks, m):
        hit = 0
        for x in combo:
            hit |= x
        n = bin(hit).count("1")
        if n > best_n:
            best_n = n
    return best_n
