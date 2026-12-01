"""Face 42 cut by cut: how many pieces each line makes, and which one shaves slivers.

63 cells against 30 is not "a row is missing" -- the area table has ten values
under 5 mm2 where the reference's smallest cell is 20.  So the question is not
which line is absent but which line is cutting where there is nothing left to
separate.  Replay the plan one cut at a time, print the piece count after each,
and list the pieces under a threshold with their box and area.

    python tests/_scratch/diag42_cuts.py            # product plan
    python tests/_scratch/diag42_cuts.py cross      # cross_row straddle variant
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import cross_row as CR  # noqa: E402
from forgebridge import paving  # noqa: E402

THIN = float(sys.argv[2]) if len(sys.argv) > 2 else 5.0


def area_of(piece):
    return round(sum(paving._area(r["pts"]) for r in piece), 2)


def box_of(piece):
    ring = max(piece, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    return (round(float(ring[:, 0].min()), 2), round(float(ring[:, 0].max()), 2),
            round(float(ring[:, 1].min()), 2), round(float(ring[:, 1].max()), 2))


def main():
    index = 42
    variant = "cross" if "cross" in sys.argv else "plain"
    region, cells, cols, rows_ = CR.reference(index)
    regions = [region]
    print("plan: " + "  ".join("%s%.2f" % (a, p) for p, a, _ in paving.plan(rows_, cols)))
    for position, axis, phase in paving.plan(rows_, cols):
        if variant == "cross" and axis == "H":
            n = CR.apply_cross(regions, position, axis)
        else:
            n = paving._apply(regions, position, axis)
        thin = sorted((area_of(p), box_of(p)) for p in regions if abs(area_of(p)) < THIN)
        print("%s %.2f (%s) cut %2d  -> %2d pieces" % (axis, position, phase, n, len(regions)))
        for a, b in thin[:6]:
            print("      thin %7.3f  u %7.2f-%7.2f  v %6.2f-%6.2f" % (a, b[0], b[1], b[2], b[3]))
    print("total %d pieces" % len(regions))


if __name__ == "__main__":
    main()
