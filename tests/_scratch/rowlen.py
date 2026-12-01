"""Is the rule simply "let the row be as long as it can be"?

Section 61 left one degree of freedom: which verticals come before the row.  The
row itself is not a choice -- it is one straight line and it separates whichever
strips it can, so the only thing an order decides is how much of the row survives.
If MoI's answer is the order that leaves the longest row, the freedom is gone: no
key, no cost, just "do not cut what the row needs".

This sweeps all 4096 subsets and records, for each, the total length of the row
segments it ends up with, next to the cells and the match against the reference.
The reference is 18 cells and 18/18; the question is where it sits in row length.

    ./runtime/python.exe tests/_scratch/rowlen.py
    ./runtime/python.exe tests/_scratch/rowlen.py --top 30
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


def row_len(boxes, tol=0.15):
    """Total width of every row segment, both rows together."""
    by_v = {}
    for b in boxes:
        for v in (b[2], b[3]):
            by_v.setdefault(round(v, 2), []).append(b)
    total = 0.0
    for v, group in by_v.items():
        if v <= 1.6 or v >= 74.9:
            continue
        for i, a in enumerate(group):
            for c in group[i + 1:]:
                if abs(a[0] - c[0]) < tol and abs(a[1] - c[1]) < tol:
                    total += abs(a[1] - a[0])
    return total


def main():
    top = 10
    if "--top" in sys.argv:
        top = int(sys.argv[sys.argv.index("--top") + 1])

    region = ar.load(288)
    boxes = lc.openings(region)
    want = rp.ref_boxes()
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)

    out = []
    for mask in range(1 << len(us)):
        defer = {us[i] for i in range(len(us)) if mask >> i & 1}
        regions = po.run(region, rows, us, defer)
        ours = {rp.box(r) for r in regions}
        out.append((row_len(sorted(ours)), len(ours & want), len(ours - want),
                    len(regions), frozenset(defer)))

    out.sort(key=lambda r: -r[0])
    print("%-34s %8s %6s %9s %6s"
          % ("waits", "row len", "cells", "extents", "extra"))
    for ln, hit, extra, cells, defer in out[:top]:
        print("%-34s %8.1f %6d %9d %6d"
              % (", ".join("%.1f" % u for u in sorted(defer)) or "-",
                 ln, cells, hit, extra))

    best_ln = out[0][0]
    at_best = [r for r in out if r[0] >= best_ln - 1e-6]
    print("\nlongest row: %.1f mm from %d subset(s)" % (best_ln, len(at_best)))
    exact = [r for r in out if r[1] == len(want) and r[2] == 0]
    for ln, hit, extra, cells, defer in exact:
        print("reference match: row %.1f mm, cells %d, waits %s"
              % (ln, cells, ", ".join("%.1f" % u for u in sorted(defer))))

    hit18 = [r for r in out if r[1] == len(want)]
    if hit18:
        print("\n18/18 subsets: %d, their row lengths %s"
              % (len(hit18), sorted({round(r[0], 1) for r in hit18}, reverse=True)))
    zero_extra = [r for r in out if r[2] == 0]
    if zero_extra:
        print("zero-extra subsets: %d, longest row among them %.1f mm, longest overall %.1f mm"
              % (len(zero_extra), max(r[0] for r in zero_extra), best_ln))


if __name__ == "__main__":
    main()
