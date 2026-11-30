"""Does the STEP bound order decide the six remaining ties?

MoI reads the STEP file directly, and the bounds of the paved face are not in
any geometric order there -- the first bound is the narrow slot at u=382, which
is exactly where the first cell boundary falls.  Our loader hands the rings back
sorted by u, so any "first one wins" rule is running on the wrong order.  This
script puts the rings in the file's order and re-runs the recursion.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import replay

# bound centres of face #25539 in D:/moi_capture/p04.stp, read by step_bounds.py
FILE_ORDER = [382.0, 222.0, 194.0, 166.0, 138.0, 110.0, 278.0, 250.0, 86.0,
              352.0, 312.0, 390.5, 324.5, 304.5, 344.5, 284.5, 104.5, 254.5,
              234.5, 214.5, 194.5, 164.5, 144.5, 124.5]

_real_load = ar.load


def load(index, path=None, pick=None):
    rings = _real_load(index, path, pick) if path else _real_load(index)
    if not FILE_ORDER or len(rings) < 3:
        return rings

    def rank(ring):
        pts = ring["pts"]
        cu = 0.5 * (float(pts[:, 0].min()) + float(pts[:, 0].max()))
        return min(range(len(FILE_ORDER)), key=lambda k: abs(FILE_ORDER[k] - cu))

    openings = sorted(rings[1:], key=rank)
    return [rings[0]] + openings


def main():
    ar.load = load
    print("rings in file order:")
    for k, ring in enumerate(ar.load(288)[1:12], 1):
        p = ring["pts"]
        print("  %2d  u %7.2f..%7.2f" % (k, p[:, 0].min(), p[:, 0].max()))
    for how in ("lifo", "left", "rings"):
        regions, cuts = replay.run(how, limit=60)
        print("%-8s %s" % (how, replay.score(regions, cuts)))
        print("   cuts", [("%s%.1f" % (a, p)) for a, p, _ in cuts])


if __name__ == "__main__":
    main()
