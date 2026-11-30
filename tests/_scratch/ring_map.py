"""The original region's rings, and the cuts each one can give.

first_fit walks the rings in the order they load and takes the first usable
edge, which lands on V 382.0 -- the first hole ring.  The reference's second cut
is V 344.5, which lives deep in the array.  So the question is not *which* edge,
but *which ring the walk reaches next*.

Print every ring with its index, its first point, and the cuts it can give, so
the reference's cuts can be placed on the rings they come from.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import replay


def cuts_of_ring(region, ri):
    ring = region[ri]
    out = []
    for i, j, e, span, cuttable in ar.runs(ring):
        if not cuttable or not e.get("line"):
            continue
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        trial = ar.split_region(region, e["mid"], d)
        if not (trial and len(trial) == 2 and all(trial)):
            continue
        axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        out.append((axis, pos, span))
    return out


def main():
    region = ar.load(288)
    print("region: %d rings" % len(region))
    print("ring   pts   x0..x1        y0..y1        cuts  (V/H pos @ len)")
    for ri, ring in enumerate(region):
        pts = ring["pts"]
        cuts = cuts_of_ring(region, ri)
        head = "  %2d  %4d  %6.1f..%6.1f  %5.1f..%5.1f  %2d" % (
            ri, len(pts), pts[:, 0].min(), pts[:, 0].max(),
            pts[:, 1].min(), pts[:, 1].max(), len(cuts))
        shown = []
        for axis, pos, span in cuts[:6]:
            tag = "*" if replay.is_ref(axis, pos) else " "
            shown.append("%s%s%.1f@%.1f" % (tag, axis, pos, span))
        print(head + "  " + " ".join(shown) + (" ..." if len(cuts) > 6 else ""))
    print("\n* = a position that appears in the reference's cut list")


if __name__ == "__main__":
    main()
