"""Ask the constraints instead of the score: which wait-sets keep every opening
accounted for?

Sections 59.2, 60.6 and 61 turned "why those two verticals wait" into a chain:

  1  every opening is crossed by some line
  2  an opening no vertical passes through is closed by a row over its column
  3  a row is one straight line, and it separates whichever strips it can

Steps 1 and 2 are constraints, not preferences; step 3 is geometry.  If 1 and 2
are enough to single out {194.5, 304.5}, then the wait set is derived rather than
measured, and section 53.3's uniqueness stops being an observation.

This walks all 4096 subsets, keeps the ones that satisfy both constraints, and
reports what each of them scores -- cells, extents, extra -- so the answer can be
either "the constraints pick it" or "they do not, and the score is still needed".

    ./runtime/python.exe tests/_scratch/constrain.py
    ./runtime/python.exe tests/_scratch/constrain.py --verbose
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


def row_segments(boxes, tol=0.15):
    """Row segments read off a cell set: shared v edges with their u spans."""
    by_v = {}
    for b in boxes:
        for v in (b[2], b[3]):
            by_v.setdefault(round(v, 2), []).append(b)
    out = []
    for v, group in by_v.items():
        if v <= 1.6 or v >= 74.9:
            continue
        for a in group:
            for c in group:
                if a is c:
                    continue
                if abs(a[0] - c[0]) < tol and abs(a[1] - c[1]) < tol:
                    out.append((v, a[0], a[1]))
    return out


def main():
    verbose = "--verbose" in sys.argv
    region = ar.load(288)
    boxes = lc.openings(region)
    want = rp.ref_boxes()

    def score(regions):
        ours = {rp.box(r) for r in regions}
        return len(ours & want), len(ours - want)

    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("face 288: %d verticals, rows %s" % (len(us), ["%.2f" % v for v in rows]))
    walls = [0.0] + us + [425.0]

    # 1. openings no vertical can ever cross -- these are the ones a row must close
    need_row = []
    for o in boxes:
        if any(o["u0"] + EPS < u < o["u1"] - EPS for u in us):
            continue
        lo = max(w for w in walls if w <= o["u0"] + EPS)
        hi = min(w for w in walls if w >= o["u1"] - EPS)
        band = 0.5 * (o["v0"] + o["v1"])
        need_row.append((o, lo, hi, band))
    print("openings no vertical crosses: %d" % len(need_row))
    for o, lo, hi, band in need_row:
        print("  u %.1f-%.1f  band v %.1f  column %.1f-%.1f"
              % (o["u0"], o["u1"], band, lo, hi))

    ok_sets = []
    for mask in range(1 << len(us)):
        defer = {us[i] for i in range(len(us)) if mask >> i & 1}
        regions = po.run(region, rows, us, defer)
        segs = row_segments([rp.box(r) for r in regions])
        good = True
        for o, lo, hi, band in need_row:
            found = any(abs(v - band) <= 2.0 and a <= lo + 0.3 and b >= hi - 0.3
                        for v, a, b in segs)
            if not found:
                good = False
                break
        if not good:
            continue
        hit, extra = score(regions)
        ok_sets.append((hit, extra, len(regions), frozenset(defer)))

    print("\nsubsets that satisfy both constraints: %d of 4096" % len(ok_sets))
    ok_sets.sort(key=lambda r: (-r[0], r[1]))
    print("%-34s %6s %9s %6s" % ("waits", "cells", "extents", "extra"))
    for hit, extra, cells, defer in ok_sets[:20] if not verbose else ok_sets:
        print("%-34s %6d %9d %6d"
              % (", ".join("%.1f" % u for u in sorted(defer)) or "-",
                 cells, hit, extra))

    exact = [r for r in ok_sets if r[0] == len(want) and r[1] == 0]
    print("\nexactly 18/18 and no extra: %d" % len(exact))
    for hit, extra, cells, defer in exact:
        print("  %s" % (", ".join("%.1f" % u for u in sorted(defer)) or "-"))


if __name__ == "__main__":
    main()
