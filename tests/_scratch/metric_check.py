"""Check the ring metric itself before trusting a score.

A ring is a closed loop of points, so "the same ring" must not depend on which
vertex the file happens to list first, nor on whether the loop runs clockwise or
counter-clockwise.  ``canonical`` turns a ring into one key for that, and
``ring_edges`` answers the same question a completely different way — as the
sorted multiset of undirected edges — so the two can be compared:

    python metric_check.py <ours.fbx> <ref.obj>

If ``canonical`` ever reports fewer matches than ``edges``, the metric has a false
negative and the score understates the model.
"""
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from ring_match import canonical, ring_edges, simplify  # noqa: E402
from ring_match_auto import load_ours, planar_layers, rings_at  # noqa: E402
from wire_diff import read, weld  # noqa: E402


def main():
    ours_path, ref_path = sys.argv[1], sys.argv[2]
    ov, of = load_ours(ours_path, 1000.0)
    rv, rf = weld(*read(ref_path))
    ov = ov + (rv.min(axis=0) - ov.min(axis=0))
    print("%-9s %5s %5s %6s %6s" % ("level", "ours", "ref", "canon", "edges"))
    hit = total = 0
    layers = planar_layers(rv, rf, 3)
    ours_layers = planar_layers(ov, of, 512)
    for axis, level, _ in layers:
        # Pair layers the same way the score does, or a 0.07 mm offset would show
        # "ours 0" here and read like a metric bug that is already fixed.
        gap, near = min(
            ((abs(l - level), l) for a, l, _ in ours_layers if a == axis),
            default=(float("inf"), level),
        )
        at = near if gap <= 0.5 else level
        a = [simplify(r) for r in rings_at(ov, of, axis, at)]
        b = [simplify(r) for r in rings_at(rv, rf, axis, level)]
        same = len({canonical(r) for r in a} & {canonical(r) for r in b})
        other = len({ring_edges(r) for r in a} & {ring_edges(r) for r in b})
        print("%-9.3f %5d %5d %6d %6d%s"
              % (level, len(a), len(b), same, other,
                 "" if same == other else "  <-- metric disagrees"))
        hit += same
        total += len(b)
    print("total %d/%d (%.0f%%)" % (hit, total, 100.0 * hit / max(total, 1)))


main()
