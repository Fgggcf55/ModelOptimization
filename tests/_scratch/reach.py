"""How far each vertical actually needs to go.

A vertical exists to split the openings it straddles.  If every one of those
openings ends below the upper row, the vertical has no reason to go above it --
and once it stops, line_class.row_spans merges the two strips into one gap, which
is why the row segment 164.5..222 exists at all.  So the two questions -- which
verticals are short, and which gaps get a row -- are one question, and this file
settles it by measuring, for each vertical, the far end of what it serves.

Reach is reported three ways so that a rule can be read off whichever one holds:
the far end of the straddled openings themselves, of their centres, and of the
row band each of them occupies.

    ./runtime/python.exe tests/_scratch/reach.py
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402

ROWS = (15.7, 55.8)
EDGE = 75.0


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    ref = {round(u, 1): (a, b) for u, a, b in cm.VERTICALS}
    print("  u      ref top  straddled openings (ring: v0..v1)            max v1  max vc")
    for u, a, b in cm.VERTICALS:
        hits = [o for o in boxes if o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6]
        far = max((o["v1"] for o in hits), default=float("nan"))
        cen = max(((o["v0"] + o["v1"]) / 2 for o in hits), default=float("nan"))
        txt = " ".join("%d:%.1f-%.1f" % (o["ring"], o["v0"], o["v1"]) for o in hits)
        print("  %5.1f  %5.1f   %-46s %6.1f  %6.1f"
              % (u, ref[u][1], txt or "-", far, cen))
    print("\n  rows %s, edge %.1f" % (ROWS, EDGE))

    print("\n  the same, but only openings not already split by another vertical")
    for u, a, b in cm.VERTICALS:
        hits = [o for o in boxes if o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6]
        mine = []
        for o in hits:
            others = [w for w, _, _ in cm.VERTICALS
                      if abs(w - u) > 1e-6 and o["u0"] - 1e-6 <= w <= o["u1"] + 1e-6]
            mine.append((o, others))
        solo = [o for o, others in mine if not others]
        far = max((o["v1"] for o in solo), default=float("nan"))
        print("  %5.1f  ref %5.1f  shared %-22s solo %-22s solo far %.1f"
              % (u, ref[u][1],
                 ",".join(str(o["ring"]) for o, oth in mine if oth) or "-",
                 ",".join(str(o["ring"]) for o in solo) or "-", far))


if __name__ == "__main__":
    main()
