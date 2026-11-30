"""First fit instead of cheapest: walk the edge array, cut the first usable edge.

Sweeping CLOSED_COST showed the first cut jumps from 56 to 324.5 and never
reaches 382, whose 4776 ranks behind 3543.  If the cut is chosen as the cheapest
edge, 382 can never be first.  But 382 *is* first -- it is the first FACE_BOUND
in the file and the ring order we load is exactly that order.

So try the other reading of the loop in tessellate2.c: it walks the face's edge
array and takes the first edge that gives a usable cut, rather than the minimum.
The array order is the ring order, which is the file's bound order.

Three walk orders are tried, because which one MoI sees depends on how the
sub-face's array is rebuilt after a cut:
  file   -- rings in the order they load
  left   -- the leftmost live region first
  right  -- the rightmost live region first
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import replay


def run(order="file", limit=60, trace=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        if order == "left":
            k = min(live, key=lambda i: min(float(q["pts"][:, 0].min()) for q in regions[i]))
        elif order == "right":
            k = max(live, key=lambda i: max(float(q["pts"][:, 0].max()) for q in regions[i]))
        else:
            k = live[0]
        region = regions[k]
        # the outer bound is written last in the file, and its edges cannot cut
        # the face they bound, so the walk starts at the openings
        pick = None
        for ri in range(1, len(region)):
            for i, j, e, span, cuttable in ar.runs(region[ri]):
                if not cuttable or not e.get("line"):
                    continue
                d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
                trial = ar.split_region(region, e["mid"], d)
                if trial and len(trial) == 2 and all(trial):
                    pick = (0.0, ri, i, j, e, span)
                    break
            if pick:
                break
        if pick is None:
            regions.pop(k)
            regions.append(region)
            continue
        cost, ri, i, j, e, span = pick
        axis, pos, d = replay.line_of(pick)
        regions.pop(k)
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, cost))
        if trace:
            print("  %2d %s %8.3f cost %6d  region rings %d -> %d+%d"
                  % (len(cuts), axis, pos, cost, len(region), len(left), len(right)))
        if not left or not right:
            regions.append(region)
            print("  !! degenerate split at %s %.3f" % (axis, pos))
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            print("  !! limit")
            break
    return regions, cuts


def main():
    want = replay.ref_boxes()
    for order in ("file", "left", "right"):
        regions, cuts = run(order)
        st = replay.score(regions, cuts)
        print("%-6s cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d  holes %d"
              % (order, st["cells"], st["cuts"], st["hu"], st["hv"],
                 st["both"], st["extra"], st["with_hole"]))
        print("   first six: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:6]])


if __name__ == "__main__":
    main()
