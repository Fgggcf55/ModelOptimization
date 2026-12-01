"""On face 42 a cell is not a rectangle, so boxes are the wrong yardstick.

The reference cell that spans u 25.75-35.25 has 91 vertices: it runs up the wall
at u = 25.75, goes round the pin's circle, and comes back.  Every cell on this
face is a walk outline with the openings spliced into it as notches, exactly as
`split` leaves them.  So the outer box of such a cell covers the notches of its
neighbours, and "same box" counts a cell as wrong when only its notch differs.

Area is what survives: a cell's area is what the walk enclosed, notch and all.
This prints the two area lists (ours, reference) sorted, the totals, and how
many values pair up within a tenth of a square millimetre.

    python tests/_scratch/diag42_area.py           # product decompose, 288 order
    python tests/_scratch/diag42_area.py cross     # the cross_row variant
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import other_faces as O  # noqa: E402
from forgebridge import paving  # noqa: E402

import cross_row  # noqa: E402

LEVEL = {288: 0.0, 42: 2.5, 155: 15.0}


def areas(cells):
    """Enclosed area of each cell: a reference cell is one ring, ours is a region.

    A region's rings carry the sign of their winding, so the outer ring and its
    holes add up to the material the cell really covers.  That is the quantity a
    notch changes and a box does not see.
    """
    out = []
    for c in cells:
        if isinstance(c, list) and c and isinstance(c[0], dict):
            out.append(round(sum(paving._area(r["pts"]) for r in c), 2))
        else:
            out.append(round(abs(paving._area(c)), 2))
    return sorted(out)


def pair(a, b, tol=0.1):
    """How many values of ``a`` find a partner in ``b``."""
    pool = list(b)
    hit = 0
    for x in a:
        best = None
        for i, y in enumerate(pool):
            d = abs(x - y)
            if d <= tol and (best is None or d < best[0]):
                best = (d, i)
        if best:
            hit += 1
            pool.pop(best[1])
    return hit


def main():
    variant = "cross" if "cross" in sys.argv else "plain"
    for index in (288, 42, 155):
        region = ar.load(index)
        ux, vy = O.axes(index)
        ref = O.keep_largest(
            O.to_uv(O.ref_cells(LEVEL[index]), region,
                    1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
        if variant == "cross":
            got, _, _, _ = cross_row.run(index)
        else:
            got = paving.decompose(region, cross_row.reference(index)[2],
                                   cross_row.reference(index)[3])
        ra, ga = areas(ref), areas(got)
        print("face %3d  %-5s  cells %2d / %2d   area sum %.1f / %.1f   paired %d (tol .1)"
              % (index, variant, len(ga), len(ra), sum(ga), sum(ra), pair(ga, ra)))
        print("   ref  " + " ".join("%.1f" % x for x in ra))
        print("   ours " + " ".join("%.1f" % x for x in ga))


if __name__ == "__main__":
    main()
