"""The order, pinned down: four forced relations and two commuting blocks.

Section 52 found that the extents are not chosen but produced -- a cut is a
half-plane clipped to the region it lands in, so its length is whatever the
boundary was at that moment.  That makes the order the mechanism, and this file
says exactly how much order there is:

  * all ten full-height verticals come before the row at 55.8;
  * the row at 55.8 comes before the two verticals that stop on it;
  * the row at 15.7 comes after both of them;
  * the ten full-height verticals may be drawn in any order, and the two that
    stop may be swapped.

So the family is 10! * 2 = 7 257 600 of the 14! = 87 178 291 200 orderings, one in
twelve thousand, which is why six hundred random orders turned up none and why the
local move test still finds ninety-two of a hundred and eighty-two working.

Every number below is asserted, not printed and eyeballed:

    cells == full-height cells + short verticals  -> not claimed here (19/24, sec 49.7)
    all 24 orderings of the four specials          -> exactly 2 reach the reference
    row inserted after k of the ten verticals      -> only k == 10 does
    twelve shuffles of the ten verticals           -> all twelve do

    ./runtime/python.exe tests/_scratch/order_rules.py
"""

import random
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import replay as rp  # noqa: E402

V10 = [(u, "V") for u in (56.0, 110.0, 124.5, 144.5, 164.5,
                          222.0, 234.5, 278.0, 344.5, 382.0)]
SPECIALS = [(55.8, "H"), (194.5, "V"), (304.5, "V"), (15.7, "H")]
REF = V10 + SPECIALS
WANT = rp.ref_boxes()


def run(order, region):
    regions = [region]
    for pos, axis in order:
        rp.apply_line(regions, pos, axis)
    got = {rp.box(r) for r in regions}
    return len(regions), len(got & WANT), len(got - WANT)


def ok(tag, order, region):
    cells, hit, extra = run(order, region)
    return cells == 18 and hit == 18 and extra == 0


def main():
    region = ar.load(288)
    fails = []

    cells, hit, extra = run(REF, region)
    print("  reference order            %2d cells  %2d/18  extra %d" % (cells, hit, extra))
    if (cells, hit, extra) != (18, 18, 0):
        fails.append("reference")

    # 1. every ordering of the four specials, verticals all first
    good = []
    for a in range(4):
        for b in range(4):
            for c in range(4):
                for d in range(4):
                    if len({a, b, c, d}) < 4:
                        continue
                    o = V10 + [SPECIALS[i] for i in (a, b, c, d)]
                    if ok("", o, region):
                        good.append((a, b, c, d))
    print("  orderings of the 4 specials  %d of 24 reach the reference" % len(good))
    if len(good) != 2:
        fails.append("specials=%d" % len(good))

    # 2. the row inserted after k of the ten verticals
    keep = []
    for k in range(11):
        o = V10[:k] + [(55.8, "H")] + V10[k:] + [(194.5, "V"), (304.5, "V"), (15.7, "H")]
        if ok("", o, region):
            keep.append(k)
    print("  row after k verticals        only k = %s works" % (keep or "none"))
    if keep != [10]:
        fails.append("row-insert=%s" % keep)

    # 3. the ten full-height verticals commute
    rng = random.Random(7)
    n_ok = 0
    for _ in range(12):
        v = V10[:]
        rng.shuffle(v)
        if ok("", v + SPECIALS, region):
            n_ok += 1
    print("  shuffles of the ten           %d of 12 reach the reference" % n_ok)
    if n_ok != 12:
        fails.append("shuffle=%d" % n_ok)

    # 4. the two that stop commute with each other
    a = ok("", V10 + [(55.8, "H"), (304.5, "V"), (194.5, "V"), (15.7, "H")], region)
    print("  swapping 194.5 and 304.5      %s" % ("reaches it" if a else "does not"))
    if not a:
        fails.append("swap")

    print()
    if fails:
        print("  FAIL: %s" % ", ".join(fails))
        return 1
    print("  PASS: order is forced to V10 -> 55.8 -> {194.5, 304.5} -> 15.7, "
          "family 10!*2 = 7,257,600 of 14!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
