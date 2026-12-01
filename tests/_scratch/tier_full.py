"""At each reference cut, print the exact cost of every candidate in its tier.

tier_walk.py groups by `round(cost, 6)` and prints two decimals, so a tier of
four looks like a genuine tie.  But the cost is `(prev + own + next) / 3` on
whole edges only, and the openings on face 288 are copies of one slot shape, so
exact ties are expected -- which makes "the cheapest tier" a much coarser set
than it appeared.  If the tier really holds 138 as well as 222/278/250, then
"take 222" cannot be read as ascending or descending, and the reference's pick
has to come from somewhere else.

    ./runtime/python.exe tests/_scratch/tier_full.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import hole_retire as hr            # noqa: E402
import primal_recursion as pr       # noqa: E402
import replay as rp                 # noqa: E402
from tier_walk import line_of, pool  # noqa: E402


def main():
    region = hr.region_288()
    owner = hr.build_owner(region)
    dead = set()
    regions = [region]
    for step, (pos, axis) in enumerate(rp.REF_ORDER, 1):
        face, target = None, None
        for reg in regions:
            if len(reg) <= 1:
                continue
            m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
            d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
            left, right = pr.split_region(reg, m, d)
            if left and right:
                face, target = reg, (m, d)
                break
        if face is None:
            continue
        rows = pool(face, owner, dead)
        hit = [q for q in rows if q[2] == axis and abs(q[3] - pos) < 0.3]
        if not hit:
            print("cut %d %s%.1f  not a candidate" % (step, axis, pos))
            continue
        cost = hit[0][0]
        tier = [q for q in rows if q[0] == cost]
        print("cut %2d  %s %6.1f  cost %.9f  rings %d  cands %d  tier %d"
              % (step, axis, pos, cost, len(face), len(rows), len(tier)))
        for q in sorted(tier, key=lambda z: z[3]):
            print("        hid %2d  %s %6.1f  cost %.9f%s"
                  % (q[1], q[2], q[3], q[0],
                     "   <== reference" if q is hit[0] else ""))
        sys.stdout.flush()
        m, d = target
        for ring in face:
            if hr.is_hole(ring) and hr.crossed(ring, m, d):
                h = hr.ring_hid(ring, owner)
                if h is not None:
                    dead.add(h)
        left, right = pr.split_region(face, m, d)
        regions = [g for g in regions if g is not face] + [left, right]


if __name__ == "__main__":
    main()
