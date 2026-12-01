"""The cheapest tier is one huge tie; is the reference just taking the leftmost?

tier_full.py shows the tier after V56 holds 45 candidates at 3543.280970 -- ten
verticals and thirty-one horizontals, all exactly equal, because every opening is
a copy of one slot shape and the cost only reads whole edges.  So "cheapest tier,
then some hole" cannot be the rule: within that tier the reference takes 124.5,
which is the leftmost vertical of the seven; at the previous cut it takes 110,
also the leftmost of three.

That suggests the tie key is simply position.  This runs the recursion with the
position key in both signs, in all three axis precedences, and scores the cut
sequence against the reference order, not just the final cells.

    ./runtime/python.exe tests/_scratch/tier_rule.py
"""
import itertools
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar          # noqa: E402
import hole_retire as hr            # noqa: E402
import primal_recursion as pr       # noqa: E402
import replay as rp                 # noqa: E402


def line_of(e):
    d = np.asarray(e["nrm"], dtype=float)
    d = d / max(float(np.hypot(*d)), 1e-12)
    m = np.asarray(e["mid"], dtype=float)
    if abs(d[0]) < 1e-6:
        return "V", float(m[0])
    if abs(d[1]) < 1e-6:
        return "H", float(m[1])
    return "?", float("nan")


def run(region, order="VH", sign=1, pairs=True, limit=400):
    owner = hr.build_owner(region)
    dead, stack, cells, cuts = set(), [region], [], []
    while stack:
        face = stack.pop()
        cand = ar.candidates(face) if len(face) > 1 else []
        if pairs and cand:
            for ri, ring in enumerate(face):
                if hr.is_hole(ring):
                    cand = cand + hr.pair_rows(ring, ri)
        rows = []
        for r in cand:
            a, pos = line_of(r[4])
            if a == "?":
                continue
            ring = face[r[1]]
            hid = hr.ring_hid(ring, owner) if hr.is_hole(ring) else -1
            if hid in dead:
                continue
            if order == "VH":
                arank = 0 if a == "V" else 1
            elif order == "HV":
                arank = 0 if a == "H" else 1
            else:
                arank = 0
            rows.append(((round(r[0], 6), arank, sign * pos, r[1], r[2]), r, a, pos))
        if not rows or len(cuts) >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda x: x[0])
        _, r, a, pos = rows[0]
        m = np.asarray(r[4]["mid"], dtype=float)
        d = np.asarray(r[4]["nrm"], dtype=float)
        d = d / max(float(np.hypot(*d)), 1e-12)
        for ring in face:
            if hr.is_hole(ring) and hr.crossed(ring, m, d):
                h = hr.ring_hid(ring, owner)
                if h is not None:
                    dead.add(h)
        left, right = pr.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        cuts.append((a, pos))
        stack.extend([left, right])
    return cuts, cells


def score(cuts, ref):
    """Longest prefix of the reference the run reproduces, and total hits."""
    pre = 0
    for (a, p), (rp_, ra) in zip(cuts, ref):
        if a != ra or abs(p - rp_) > 0.35:
            break
        pre += 1
    hit = sum(1 for a, p in cuts
              if any(a == ra and abs(p - rp_) <= 0.35 for rp_, ra in ref))
    return pre, hit


def main():
    region = hr.region_288()
    ref = rp.ref_boxes()
    reforder = [(a, p) for p, a in rp.REF_ORDER]
    print("reference: %d cuts, %d cells" % (len(reforder), len(ref)))
    print("%-4s %5s %4s %6s %6s %6s  %s"
          % ("ord", "sign", "cuts", "cells", "boxes", "prefix", "note"))
    best = None
    for order, sign in itertools.product(("VH", "HV", "none"), (1, -1)):
        cuts, cells = run(region, order, sign)
        ours = {rp.box(c) for c in cells}
        hit = len(ours & ref)
        pre, total = score(cuts, reforder)
        note = "EXACT" if (len(cells) == 18 and ours == ref) else "%d/14 in ref" % total
        print("%-4s %5d %4d %6d %6d %6d  %s"
              % (order, sign, len(cuts), len(cells), hit, pre, note))
        sys.stdout.flush()
        row = (pre, hit, -abs(len(cells) - 18), order, sign, cuts)
        if best is None or row[:3] > best[:3]:
            best = row
    pre, hit, _, order, sign, cuts = best
    print("\nbest: order=%s sign=%d  prefix %d/14  %d/18 boxes"
          % (order, sign, pre, hit))
    print("%-4s %-6s %8s   %s" % ("cut", "got", "reference", "diff"))
    for n, ((a, p), (ra, rpos)) in enumerate(zip(cuts, reforder), 1):
        same = a == ra and abs(p - rpos) <= 0.35
        print("%-4d %-6s %8s   %s" % (n, "%s%.1f" % (a, p),
                                      "%s%.1f" % (ra, rpos), "" if same else "<--"))
    for n, (a, p) in enumerate(cuts[len(reforder):], len(reforder) + 1):
        print("%-4d %-6s %8s   extra" % (n, "%s%.1f" % (a, p), "-"))


if __name__ == "__main__":
    main()
