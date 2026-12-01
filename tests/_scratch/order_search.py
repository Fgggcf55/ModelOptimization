"""Is the order a free variable, or does it decide?

Everything up to here compared final shapes: which cells exist.  Four surfaces --
cost, rectangularity, row-segment change, static predicate -- all failed to
separate 304.5 from 278 on that layer (sections 48-51).  But apply_line does not
draw a line of given length; it splits a region by a half-plane, and the segment
drawn is wherever the region's boundary happened to be.  So the extent of a cut is
decided at the moment it is made, and the order is a real degree of freedom, not a
notation.

The mechanism, concretely, on face 288: ring 3 straddles v = 55.8.  Before the row
is drawn it is a closed hole, and a vertical through it is a full barrier -- the
cut runs from floor to ceiling, giving a full-height vertical.  After the row is
drawn, the same hole is an open notch on that region's top edge, and the vertical
now only has to reach the notch -- the cut stops at 55.8.  Same two lines, same
positions, two different drawings, 17 cells and 18 cells.

So the question this file answers is not "which order is right" but "how much
freedom is there".  It walks every order (memoised on region geometry + the set of
lines not yet used) and keeps the ones that reach the reference exactly, then asks:

  * how many orders reach it,
  * which lines can be drawn first,
  * and whether the orders share a prefix -- a prefix would be the rule, and the
    absence of one would say the order is not a degree of freedom we can pin.

    ./runtime/python.exe tests/_scratch/order_search.py
    ./runtime/python.exe tests/_scratch/order_search.py --prefix    per-position
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import replay as rp  # noqa: E402

LINES = [("V", u) for u, _a, _b in cm.VERTICALS] + \
        [("H", v) for v in sorted({v for v, _a, _b in cm.HORIZONTALS}, reverse=True)]
NAMES = ["%s%.1f" % (a, p) for a, p in LINES]

GOAL_CELLS = 18
MAX_STATES = 200000


def ring_fp(ring):
    p = ring["pts"]
    return tuple((round(float(x), 3), round(float(y), 3)) for x, y in p[:, :2])


def state_fp(regions, left):
    return (tuple(sorted(tuple(ring_fp(r) for r in reg) for reg in regions)),
            tuple(sorted(left)))


def apply(regions, idx):
    axis, pos = LINES[idx]
    new = list(regions)
    n = rp.apply_line(new, pos, axis)
    return new, n


def achieved(regions):
    if len(regions) != GOAL_CELLS:
        return False
    return {rp.box(r) for r in regions} == rp.ref_boxes()


class Search:
    """Every order that draws all fourteen lines and lands on the reference.

    Two prunings do the work, and both are exact rather than heuristic:

      * the cell count never falls -- a split replaces one region with two, so once
        it is above eighteen no continuation can come back;
      * every line still to be drawn adds at least one cell, so a state that cannot
        reach eighteen even if all of them split has nothing left to offer.

    Lines that split nothing are not branches at all: drawing a half-plane that
    misses every region changes no geometry, so it is the same as not drawing it,
    and counting it would inflate the order count with permutations of no-ops.
    """

    def __init__(self):
        self.memo = {}
        self.count = 0

    def solve(self, regions, left):
        key = state_fp(regions, left)
        if key in self.memo:
            return self.memo[key]
        self.count += 1
        if self.count % 20000 == 0:
            print("    ... %d states, %d cells, %d lines left"
                  % (self.count, len(regions), len(left)), flush=True)
        if self.count > MAX_STATES:
            raise RuntimeError("state cap")
        if len(regions) > GOAL_CELLS:
            self.memo[key] = (False, 0)
            return self.memo[key]
        if achieved(regions):
            self.memo[key] = (True, 1)
            return self.memo[key]
        ok_any, ways = False, 0
        for idx in sorted(left):
            new, n = apply(regions, idx)
            if n == 0:
                continue
            ok, w = self.solve(new, left - {idx})
            if ok:
                ok_any, ways = True, ways + w
        self.memo[key] = (ok_any, ways)
        return self.memo[key]

    def children(self, regions, left):
        out = []
        for idx in sorted(left):
            new, n = apply(regions, idx)
            if n == 0:
                continue
            rest = left - {idx}
            key = state_fp(new, rest)
            if key in self.memo and self.memo[key][0]:
                out.append((idx, new, rest, self.memo[key][1], n))
        return out


def main():
    region = ar.load(288)
    s = Search()
    try:
        ok, ways = s.solve([region], frozenset(range(len(LINES))))
    except RuntimeError:
        print("state cap %d hit after %d states" % (MAX_STATES, s.count))
        return
    print("orders that reach the reference exactly: %s" % ("yes" if ok else "no"))
    print("  distinct orders: %d" % ways)
    print("  states visited:  %d   memoised: %d" % (s.count, len(s.memo)))

    root = ([region], frozenset(range(len(LINES))))
    print("\n  lines that can be drawn first:")
    for idx, _n, _r, w, n in s.children(*root):
        print("    %-8s %2d split  on %d orders" % (NAMES[idx], n, w))

    if "--prefix" not in sys.argv:
        return

    here = [root]
    for depth in range(len(LINES)):
        position = {}
        nxt = []
        for regions, left in here:
            for idx, new, rest, w, n in s.children(regions, left):
                position[NAMES[idx]] = position.get(NAMES[idx], 0) + w
                nxt.append((new, rest))
        if not position:
            break
        print("\n  position %2d: %d lines possible, %d live states"
              % (depth + 1, len(position), len(nxt)))
        print("    %s" % "   ".join("%s(%d)" % (k, position[k])
                                    for k in sorted(position)))
        # prune to states that still differ, to keep this linear-ish
        seen, keep = set(), []
        for regions, left in nxt:
            key = state_fp(regions, left)
            if key in seen:
                continue
            seen.add(key)
            keep.append((regions, left))
        here = keep
        if not here:
            break


if __name__ == "__main__":
    main()
