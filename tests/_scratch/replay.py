"""Can a deterministic tie-break reach the reference's sixteen lines?

Every cut here is chosen the same way the reference chooses it -- the cheapest
candidate in the face, cut as a full line -- so the only freedom left is what to
do when candidates tie, and which region to serve next.  This runs the recursion
under a few of those policies and scores each one against the reference's cells:

    * `dfs`     the region stack (what arc_recursion does today),
    * `pos`     always the cheapest in the whole face, ties by line position,
    * `posdesc` the same, ties the other way round,
    * `ring`    the same, ties by ring and edge index (the loader's order),
    * `ref`     never cut anything the reference did not cut, and see whether the
                reference's own sixteen lines are enough to leave 18 empty cells.

Scores are: how many of the sixteen lines appear (position within 0.06 mm), and
how many of the reference's cell boxes are reproduced exactly.

    python tests/_scratch/replay.py 288
    python tests/_scratch/replay.py 288 --trace
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS, reference_cells  # noqa: E402

WANT_U = sorted(u for u, _, _ in VERTICALS)
WANT_V = sorted({v for v, _, _ in HORIZONTALS})


def line_of(row):
    """(axis, position, direction) of a candidate's cut line."""
    _, _, _, _, e, _ = row
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(e["mid"][0]), np.array([0.0, 1.0])
    if abs(d[1]) < 1e-6:
        return "H", float(e["mid"][1]), np.array([1.0, 0.0])
    return "?", 0.0, d


def is_ref(axis, pos):
    want = WANT_U if axis == "V" else WANT_V
    return any(abs(pos - w) < 0.06 for w in want)


def box(cell):
    r = max(cell, key=lambda q: abs(ar.area(q["pts"])))["pts"]
    return (round(float(r[:, 0].min()), 1), round(float(r[:, 0].max()), 1),
            round(float(r[:, 1].min()), 1), round(float(r[:, 1].max()), 1))


def ref_boxes():
    out = set()
    for q in reference_cells():
        out.add((round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
                 round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1)))
    return out


# The order the reference's cut lengths imply (section 21.9): the full-height
# verticals first, then the horizontal at 55.8, then the two verticals that stop
# at it (194.5, 304.5), and the horizontal at 15.7 last.
REF_ORDER = [(u, "V") for u in (56.0, 110.0, 124.5, 144.5, 164.5, 222.0, 234.5,
                               278.0, 344.5, 382.0)] + \
            [(55.8, "H"), (194.5, "V"), (304.5, "V"), (15.7, "H")]


def apply_line(regions, pos, axis, trace=False):
    """Cut every region whose interior the line crosses; return how many."""
    split = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
        d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
        left, right = ar.split_region(region, m, d)
        if not left or not right:
            continue                     # the line misses this region
        regions.pop(k)
        regions.extend([left, right])
        split += 1
        if trace:
            print("    %s %8.3f  region %d rings -> %d+%d"
                  % (axis, pos, len(region), len(left), len(right)))
    return split


def run(policy, trace=False, limit=60):
    regions = [ar.load(288)]
    cuts = []
    while True:
        if policy == "dfs":
            idx, rows = None, None
            for k in range(len(regions) - 1, -1, -1):
                got = ar.candidates(regions[k]) if len(regions[k]) > 1 else []
                if got:
                    idx, rows = k, got
                    break
            if rows is None:
                break
            rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
            pick = rows[0]
        else:
            best = None
            for k, region in enumerate(regions):
                if len(region) <= 1:
                    continue
                for row in ar.candidates(region):
                    axis, pos, _ = line_of(row)
                    if policy == "ref" and not is_ref(axis, pos):
                        continue
                    if policy == "pos":
                        key = (round(row[0], 6), pos)
                    elif policy == "posdesc":
                        key = (round(row[0], 6), -pos)
                    elif policy == "ring":
                        key = (round(row[0], 6), row[1], row[2])
                    elif policy == "ref":
                        key = (round(row[0], 6), pos)
                    else:
                        key = (round(row[0], 6), pos)
                    if best is None or key < best[0]:
                        best = (key, k, row)
            if best is None:
                break
            idx, pick = best[1], best[2]
        cost, ri, i, j, e, span = pick
        axis, pos, d = line_of(pick)
        region = regions.pop(idx)
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, cost))
        if trace:
            print("  %2d %s %8.3f cost %6d  region %d rings -> %d+%d"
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


def region_key(regions, how):
    """Which region to serve next, out of the ones that still hold an opening."""
    live = [k for k, r in enumerate(regions) if len(r) > 1]
    if not live:
        return None
    if how == "lifo":
        return live[-1]
    if how == "fifo":
        return live[0]
    if how == "area":
        return max(live, key=lambda k: abs(ar.area(max(
            regions[k], key=lambda q: abs(ar.area(q["pts"])))["pts"])))
    if how == "rings":
        return max(live, key=lambda k: len(regions[k]))
    if how == "left":
        return min(live, key=lambda k: min(
            float(q["pts"][:, 0].min()) for q in regions[k]))
    if how == "right":
        return max(live, key=lambda k: max(
            float(q["pts"][:, 0].max()) for q in regions[k]))
    if how == "wide":
        return max(live, key=lambda k: float(max(
            q["pts"][:, 0].max() for q in regions[k])
            - min(q["pts"][:, 0].min() for q in regions[k])))
    return live[-1]


def run_regions(how, trace=False, limit=60):
    """Cheapest candidate inside one region at a time; the variant picks the region."""
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = []
        for k, region in enumerate(regions):
            if len(region) <= 1:
                continue
            rows = ar.candidates(region)
            if rows:
                live.append((k, rows))
        if not live:
            break
        if how == "lifo":
            k, rows = live[-1]
        elif how == "fifo":
            k, rows = live[0]
        elif how == "rings":
            k, rows = max(live, key=lambda kv: len(regions[kv[0]]))
        elif how == "left":
            k, rows = min(live, key=lambda kv: min(
                float(q["pts"][:, 0].min()) for q in regions[kv[0]]))
        elif how == "right":
            k, rows = max(live, key=lambda kv: max(
                float(q["pts"][:, 0].max()) for q in regions[kv[0]]))
        elif how == "wide":
            k, rows = max(live, key=lambda kv: max(
                float(q["pts"][:, 0].max()) for q in regions[kv[0]])
                - min(float(q["pts"][:, 0].min()) for q in regions[kv[0]]))
        elif how == "area":
            k, rows = max(live, key=lambda kv: abs(ar.area(max(
                regions[kv[0]], key=lambda q: abs(ar.area(q["pts"])))["pts"])))
        else:
            k, rows = live[-1]
        rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
        cost, ri, i, j, e, span = rows[0]
        axis, pos, d = line_of(rows[0])
        region = regions.pop(k)
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, cost))
        if trace:
            print("  %2d %s %8.3f cost %6d  region %d rings -> %d+%d"
                  % (len(cuts), axis, pos, cost, len(region), len(left), len(right)))
        if not left or not right:
            regions.append(region)
            print("  !! degenerate at %s %.3f" % (axis, pos))
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            print("  !! limit")
            break
    return regions, cuts


def score(regions, cuts):
    us = sorted({round(p, 2) for a, p, _ in cuts if a == "V"})
    vs = sorted({round(p, 2) for a, p, _ in cuts if a == "H"})
    hit_u = sum(1 for w in WANT_U if any(abs(u - w) < 0.06 for u in us))
    hit_v = sum(1 for w in WANT_V if any(abs(v - w) < 0.06 for v in vs))
    bad = sum(1 for r in regions if len(r) > 1)
    ours = {box(r) for r in regions}
    want = ref_boxes()
    return dict(cells=len(regions), cuts=len(cuts), hu=hit_u, hv=hit_v,
                both=len(ours & want), extra=len(ours - want), with_hole=bad)


def main():
    trace = "--trace" in sys.argv
    want = ref_boxes()
    print("%-9s %6s %5s %5s %5s %6s %6s %6s"
          % ("policy", "cells", "cuts", "u/12", "v/2", "boxes", "extra", "holes"))
    if "--order" in sys.argv:
        regions = [ar.load(288)]
        n = 0
        for pos, axis in REF_ORDER:
            n += apply_line(regions, pos, axis, trace=trace)
        st = score(regions, [("V" if a == "V" else "H", p, 0) for p, a in REF_ORDER])
        print("reference order      %6d %5d %5d %5d %6d %6d %6d"
              % (st["cells"], st["cuts"], st["hu"], st["hv"], st["both"],
                 st["extra"], st["with_hole"]))
        return

    print("region policy (cheapest inside one region at a time):")
    for how in ("lifo", "fifo", "area", "rings", "left", "right", "wide"):
        regions, cuts = run_regions(how, trace=trace)
        st = score(regions, cuts)
        print("  %-8s %6d %5d %5d %5d %6d %6d %6d"
              % (how, st["cells"], st["cuts"], st["hu"], st["hv"], st["both"],
                 st["extra"], st["with_hole"]))
    print()
    for policy in ("dfs", "pos", "posdesc", "ring", "ref"):
        regions, cuts = run(policy, trace=trace)
        s = score(regions, cuts)
        print("%-9s %6d %5d %5d %5d %6d %6d %6d"
              % (policy, s["cells"], s["cuts"], s["hu"], s["hv"],
                 s["both"], s["extra"], s["with_hole"]))
        if policy == "ref":
            us = sorted({round(p, 2) for a, p, _ in cuts if a == "V"})
            vs = sorted({round(p, 2) for a, p, _ in cuts if a == "H"})
            print("          used u %s" % us)
            print("          used v %s" % vs)
            miss = [w for w in WANT_U if not any(abs(u - w) < 0.06 for u in us)]
            print("          not used: %s" % [round(m, 1) for m in miss])
            for r in regions:
                if len(r) > 1:
                    print("          cell still holding %d rings" % len(r))
    print("\nreference boxes: %d" % len(want))


if __name__ == "__main__":
    main()
