"""Why a strip does or does not see the row: the row is a dangling cut when it
ends inside an opening.

After every vertical is cut full height, the plate is 13 vertical strips.  Cut
the row at 55.8 and only some strips actually separate -- on face 288 just three
of thirteen do, which is why most cells span the full height 1.5-75.0 and why
the reference has nine pickets rather than eighteen bricks.

The guess worth testing is topological: a straight cut separates a strip only if
both its ends land on wall, that is, only if every opening it crosses sits
strictly inside the strip.  An opening that reaches either wall makes the cut
end in void, and the strip stays one piece.

    ./runtime/python.exe tests/_scratch/row_through.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cut_model as cm      # noqa: E402
import line_class as lc     # noqa: E402
import phase_order as po    # noqa: E402
import replay as rp         # noqa: E402
import row_walk as rw       # noqa: E402
import arc_recursion as ar  # noqa: E402

EPS = 1e-6


def crossed(boxes, u0, u1, v):
    """Openings the row at ``v`` crosses inside the strip ``(u0, u1)``."""
    return [o for o in boxes
            if o["v0"] + EPS < v < o["v1"] - EPS
            and o["u1"] > u0 + EPS and o["u0"] < u1 - EPS]


def touches_wall(boxes, u0, u1, v):
    """Which of those reach a strip wall, which is what makes the cut dangle."""
    out = []
    for o in crossed(boxes, u0, u1, v):
        if o["u0"] <= u0 + EPS or o["u1"] >= u1 - EPS:
            out.append(o)
    return out


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    row = max(rows)
    print("row %.2f, %d verticals" % (row, len(us)))

    # Strips as they are after every vertical is cut, and as they become when a
    # vertical is deferred (its two neighbours merge).
    walls = [0.0] + us + [425.0]

    def cells_of(defer):
        return sorted(rp.box(r) for r in po.run(region, rows, us, defer))

    def split_here(cells, u0, u1):
        """Does the row separate the strip (u0, u1)?  Look for a cell whose
        v-span is strictly shorter than the plate inside that u-span."""
        for b in cells:
            if abs(b[0] - u0) < 0.35 and abs(b[1] - u1) < 0.35:
                if b[3] - b[2] < 70.0:
                    return True
        return False

    base = cells_of(set())
    print("\nstrips with every vertical cut (base):")
    print("%-18s %6s  %-34s %s"
          % ("strip", "row?", "openings the row crosses", "touching a wall"))
    agree = 0
    for u0, u1 in zip(walls, walls[1:]):
        cross = crossed(boxes, u0, u1, row)
        wall = touches_wall(boxes, u0, u1, row)
        got = split_here(base, u0, u1)
        pred = bool(cross) and not wall
        agree += (got == pred)
        print("%7.1f-%7.1f %6s  %-34s %s%s"
              % (u0, u1, "yes" if got else "",
                 " ".join("%.1f-%.1f" % (o["u0"], o["u1"]) for o in cross) or "-",
                 " ".join("%.1f-%.1f" % (o["u0"], o["u1"]) for o in wall) or "-",
                 "" if got == pred else "   <-- guess wrong"))
    print("\ntopological guess agrees on %d of %d strips"
          % (agree, len(walls) - 1))

    print("\nafter deferring one vertical, what its merged strip does:")
    print("%-8s %-18s %-30s %s"
          % ("waits", "merged strip", "openings the row crosses", "row?"))
    for u in us:
        merged = cells_of({u})
        lo = max([w for w in walls if w < u - EPS])
        hi = min([w for w in walls if w > u + EPS])
        cross = crossed(boxes, lo, hi, row)
        print("%-8.1f %7.1f-%7.1f %-30s %s"
              % (u, lo, hi,
                 " ".join("%.1f-%.1f" % (o["u0"], o["u1"]) for o in cross) or "-",
                 "yes" if split_here(merged, lo, hi) else "no"))


if __name__ == "__main__":
    main()
