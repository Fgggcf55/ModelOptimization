"""Is the horizontal span a parameter at all?  No -- it is a region boundary.

Section 45 left one quantity without an independent source: how far each
horizontal runs.  `replay.py --order` answers it differently.  Fed the sixteen
reference *positions* as whole lines, applied to every region that straddles them,
in the order the reference's lengths imply, the recursion lands on 18 cells, all
18 boxes exact, no extras and no ring left holding a hole.  The four horizontal
segments and the two short verticals fall out of which regions exist at the
moment the line is used: H55.8 is applied while 194.5 does not exist yet, so it
crosses it, and only afterwards can 194.5 split -- which it can only do below.

So the last unknown is not a length, it is an order.  This script asks whether
the order is free: it applies the same sixteen positions in many orders and
scores each.  If a whole family lands on the reference, the order is not
something MoI had to decide; if only a narrow class does, the class is the rule.

    ./runtime/python.exe tests/_scratch/order_test.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import replay as rp  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402


def ref_lines():
    """The sixteen positions, as (axis, position) without any extent."""
    return [("V", u) for u, _, _ in VERTICALS] + \
           [("H", v) for v, _, _ in HORIZONTALS]


def initial_cost():
    """Each position's cost in the untouched face -- the loader's own scoring."""
    out = {}
    for row in ar.candidates(ar.load(288)):
        axis, pos, _ = rp.line_of(row)
        if axis == "?":
            continue
        key = (axis, round(pos, 1))
        out[key] = min(out.get(key, 1e18), row[0])
    return out


def apply_order(order):
    regions = [ar.load(288)]
    for axis, pos in order:
        rp.apply_line(regions, pos, axis)
    return regions


def report(name, order):
    regions = apply_order(order)
    st = rp.score(regions, [(a, p, 0) for a, p in order])
    print("  %-34s %5d cells  %4d cuts  boxes %2d/18  extra %2d  holes %d"
          % (name, st["cells"], st["cuts"], st["both"], st["extra"],
             st["with_hole"]))
    return st


def main():
    lines = ref_lines()
    cost = initial_cost()
    us = sorted({p for a, p in lines if a == "V"})
    vs = sorted({p for a, p in lines if a == "H"})
    want = rp.ref_boxes()

    print("the sixteen positions, cost in the untouched face:")
    print("  %-2s %8s %10s" % ("ax", "pos", "cost"))
    for axis, pos in sorted(lines, key=lambda t: (cost.get((t[0], round(t[1], 1)), 1e18), t)):
        print("  %-2s %8.1f %10d%s"
              % (axis, pos, cost.get((axis, round(pos, 1)), -1),
                 "" if (axis, round(pos, 1)) in cost else "   (not a candidate)"))

    print("\norders:")
    report("reference order (sec 21.9)", [(a, p) for p, a in rp.REF_ORDER])
    report("cost, ties by u",
           sorted(lines, key=lambda t: (cost.get((t[0], round(t[1], 1)), 1e18), t[1])))
    report("cost, ties by u desc",
           sorted(lines, key=lambda t: (cost.get((t[0], round(t[1], 1)), 1e18), -t[1])))
    report("cost, ties by axis then u",
           sorted(lines, key=lambda t: (cost.get((t[0], round(t[1], 1)), 1e18), t)))
    report("all verticals (u), then horizontals (v)",
           [("V", u) for u in us] + [("H", v) for v in vs])
    report("all horizontals first, then verticals",
           [("H", v) for v in vs] + [("V", u) for u in us])
    report("verticals (u), H55.8, verticals, H15.7",
           [("V", u) for u in us] + [("H", 55.8)] + [("V", u) for u in us]
           + [("H", 15.7)])

    # Does the order matter at all?  Try every insertion of the two rows.
    print("\n  where the two rows sit in the vertical sequence:")
    for k in range(len(us) + 1):
        for j in range(k, len(us) + 1):
            order = ([("V", u) for u in us[:k]] + [("H", 55.8)]
                     + [("V", u) for u in us[k:j]] + [("H", 15.7)]
                     + [("V", u) for u in us[j:]])
            st = report("H55.8 after %2d V, H15.7 after %2d V" % (k, j), order)

    _ = want


if __name__ == "__main__":
    main()
