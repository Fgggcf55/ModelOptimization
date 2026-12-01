"""Is the cut set the *fewest* cuts that split every opening?  No, and by a lot.

Section 17.3 leaves one objective-looking sentence: every opening is bisected, no
opening stays whole inside a cell.  Pair that with "cuts cost something" and the
cut set would be a minimum set cover -- no score function, no tie-break, no array
order needed.  This file solves that cover exactly (branch and bound over the
openings, branching on the opening with the fewest lines left) and compares.

The answer closes the road rather than opening it: two lines suffice on face 288
(a horizontal at 15.7 and one at 56.3), and the reference used fourteen.  So
"every opening must be split" is a *property* of the result, not the objective
that produced it.  The same holds for the weaker version in cut_order.py, which
asks for the cheapest prefix of candidates that splits everything: that needs
seventeen cuts and a hundred-odd cells.

    python tests/_scratch/cut_cover.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import first_fit6 as ff6


def openings(region):
    outer = ff6.outer_index(region)
    out = []
    for i, ring in enumerate(region):
        if i == outer:
            continue
        p = ring["pts"]
        out.append((float(p[:, 0].min()), float(p[:, 0].max()),
                    float(p[:, 1].min()), float(p[:, 1].max())))
    return out


def splits(box, x, axis):
    lo, hi = (box[0], box[1]) if axis == "V" else (box[2], box[3])
    return lo + 0.05 < x < hi - 0.05


def solve(boxes):
    """Every distinct centre line, then the exact minimum cover."""
    us = sorted({round(0.5 * (b[0] + b[1]), 3) for b in boxes})
    hs = sorted({round(0.5 * (b[2] + b[3]), 3) for b in boxes})
    cand = [("V", u, frozenset(i for i, b in enumerate(boxes) if splits(b, u, "V")))
            for u in us]
    cand += [("H", v, frozenset(i for i, b in enumerate(boxes) if splits(b, v, "H")))
             for v in hs]
    full = frozenset(range(len(boxes)))
    best = {"n": len(boxes) + 1, "sets": []}

    def dfs(chosen, covered):
        if covered == full:
            k = len(chosen)
            if k < best["n"]:
                best["n"], best["sets"] = k, [frozenset(chosen)]
            elif k == best["n"]:
                best["sets"].append(frozenset(chosen))
            return
        if len(chosen) + 1 >= best["n"]:
            return
        left = full - covered
        pick = min(left, key=lambda i: sum(1 for c in cand if i in c[2]))
        for j, (_, _, s) in enumerate(cand):
            if pick in s and not s <= covered:
                dfs(chosen + [j], covered | s)

    dfs([], frozenset())
    return cand, best


def main():
    region = ar.load(288)
    boxes = openings(region)
    cand, best = solve(boxes)
    print("face 288: %d openings, %d centre-line candidates" % (len(boxes), len(cand)))
    print("minimum cover: %d lines, %d optimal solution(s)"
          % (best["n"], len(best["sets"])))
    for s in {tuple(sorted((cand[j][0], round(cand[j][1], 1)) for j in k))
              for k in best["sets"]}:
        print("  " + "  ".join("%s%.1f" % (a, x) for a, x in s))

    import cut_model as cm
    used = len(cm.VERTICALS) + len(cm.HORIZONTALS)
    print("\nthe reference used %d verticals + %d horizontal segments = %d cuts"
          % (len(cm.VERTICALS), len(cm.HORIZONTALS), used))
    print("verdict: %d would do.  Fewest-cuts is not the objective."
          % best["n"])


if __name__ == "__main__":
    main()
