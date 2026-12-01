"""Which verticals may be deferred past the row?  Enumerate instead of guessing.

`phase_order.py` tries to *derive* the deferred set from the openings and finds
the test vacuous: on face 288 not one opening starts above the row at 55.8, so
"does the column still hold a hole above the row" is false for all twelve
verticals, and deferring all twelve gives 16 cells, not 18.

So the deferred set is not a function of the openings at the row.  What is left
to ask is how big the set of *working* deferred sets is, and whether the
reference's two ({194.5, 304.5}) is distinguished inside it.  This file runs the
four phases for all 4096 subsets and tabulates the ones that reach 18 cells and
18 extents.

    ./runtime/python.exe tests/_scratch/defer_sets.py
"""
import itertools
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402

EPS = 1e-6


def live_rows(boxes, rows, us):
    """Rows whose coverage is not empty, de-duplicated by what they cut.

    `row_walk` predicts a row per band of openings, and two bands can share a
    row: 15.7 and 20.2 cut exactly the same segments, so they are one row seen
    twice.  Keeping both would cut the same places twice.
    """
    out = []
    seen = set()
    for v in sorted(rows):
        cov = tuple((round(a, 1), round(b, 1))
                    for a, b in lc.row_spans(boxes, [(u, 0.0, 75.0) for u in us], v))
        if not cov or cov in seen:
            continue
        seen.add(cov)
        out.append(v)
    return out


def run(region, rows, us, defer):
    regions = [region]
    plan = [(u, "V") for u in us if u not in defer]
    for v in sorted(rows, reverse=True):
        plan.append((v, "H"))
        plan += [(u, "V") for u in sorted(defer)]
        defer = set()
    for pos, axis in plan:
        rp.apply_line(regions, pos, axis)
    return regions


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    rows = live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]],
                     [u for u, _, _ in cm.VERTICALS])
    us = sorted(u for u, _, _ in cm.VERTICALS)
    want = rp.ref_boxes()
    print("face 288: rows after de-dup %s, %d verticals"
          % (", ".join("%.1f" % v for v in rows), len(us)))

    good = {}
    for bits in itertools.product((0, 1), repeat=len(us)):
        defer = {u for u, b in zip(us, bits) if b}
        regions = run(region, rows, us, defer)
        ours = {rp.box(r) for r in regions}
        if len(regions) == 18 and len(ours & want) == len(want):
            good[tuple(sorted(defer))] = len(defer)

    print("  %d of %d deferred sets give 18 cells and 18/18 extents"
          % (len(good), 1 << len(us)))
    by_size = {}
    for s, n in good.items():
        by_size.setdefault(n, []).append(s)
    for n in sorted(by_size):
        print("    %d deferred: %d sets" % (n, len(by_size[n])))
        for s in sorted(by_size[n])[:12]:
            print("      %s" % (", ".join("%.1f" % u for u in s) or "none"))
        if len(by_size[n]) > 12:
            print("      ... %d more" % (len(by_size[n]) - 12))

    ref = (194.5, 304.5)
    print("\n  the reference's set %s: %s"
          % (", ".join("%.1f" % u for u in ref),
             "among them" if ref in good else "NOT among them"))
    if good:
        small = min(good.values())
        print("  smallest working set has %d verticals" % small)
    return ref in good


if __name__ == "__main__":
    ok = main()
    print("\n%s" % ("PASS" if ok else "FAIL"))
