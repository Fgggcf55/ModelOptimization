"""Does a row cut a range instead of the whole width?

Face 42's reference rows do not cross the plate: 11.5 runs u 0-72, 46.85 the
whole width, 51.6 u 100-226, 56.34 u 226-261.5.  Each of those ends is a
vertical position, and by the time a row is applied the pieces are vertical
strips -- so "cut only the pieces inside the range" is exactly a clipped row,
no new geometry needed.

Two questions, both measured here:
  * if the row is clipped, does 42 come down from 63 to 30 cells?
  * the guard in `_apply` refuses to cut a piece with no opening left; the
    reference's 11.5 row cuts such pieces, so try it both ways.

    python tests/_scratch/walk_rows.py            # clipped, guard kept
    python tests/_scratch/walk_rows.py free       # clipped, guard dropped
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
from forgebridge import paving  # noqa: E402

SPAN = {11.5: (0.0, 72.0), 46.85: (0.0, 261.5), 51.6: (100.0, 226.0),
        56.34: (226.0, 261.5)}


def span_of(v):
    best = min(SPAN, key=lambda k: abs(k - v))
    return SPAN[best] if abs(best - v) < 0.5 else None


def apply_row(regions, position, axis, free=False):
    span = span_of(position)
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1 and not free:
            continue
        ring = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
        u0, u1 = float(ring[:, 0].min()), float(ring[:, 0].max())
        if span and (u0 < span[0] - 0.5 or u1 > span[1] + 0.5):
            continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def run(index, free=False, wait=()):
    region, cells, cols, rows_ = CR.reference(index)
    regions = [region]
    log = []
    for position, axis, phase in paving.plan(rows_, cols, wait):
        if axis == "H":
            n = apply_row(regions, position, axis, free)
        else:
            n = paving._apply(regions, position, axis)
        log.append((axis, position, n))
    return regions, log, cells


def report(index, free, wait=()):
    regions, log, ref_cells = run(index, free, wait)
    ra = sorted(round(abs(paving._area(c)), 2) for c in ref_cells)
    ga = A.areas(regions)
    print("face %3d  %-6s cells %2d / %2d  area %8.1f / %8.1f  paired %2d"
          % (index, "free" if free else "clip", len(ga), len(ra), sum(ga), sum(ra),
             A.pair(ga, ra)))
    print("      " + "  ".join("%s%.2f/%d" % (a, p, n) for a, p, n in log))
    print("      ours " + " ".join("%.1f" % x for x in ga))


def main():
    free = "free" in sys.argv
    if "boxes" in sys.argv:
        for index in (42,):
            regions, log, ref_cells = run(index, free)
            theirs = set(paving.boxes([[{"pts": c}] for c in ref_cells]))
            mine = paving.boxes(regions)
            print("mine %d  ref %d  shared %d" % (len(mine), len(theirs), len(set(mine) & theirs)))
            for b in sorted(mine):
                ring = [r for r in regions[paving.boxes(regions).index(b)]]
                a = round(sum(paving._area(r["pts"]) for r in ring), 1)
                print("  %s u %7.2f-%7.2f v %6.2f-%6.2f  area %8.1f"
                      % (" " if b in theirs else "x", b[0], b[1], b[2], b[3], a))
            return
    for index in (42, 288, 155):
        report(index, free)


if __name__ == "__main__":
    main()
