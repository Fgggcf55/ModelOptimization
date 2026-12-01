"""Is "waiting for the row" a property of one vertical, or of a pair of them?

Section 53.3 swept all 4096 subsets and found exactly one that reaches 18 cells
and 18 extents: {194.5, 304.5}.  That says the answer is unique, not what makes
those two special.  Section 59.8 shrank the question: hold the other eleven
fixed and let exactly one vertical wait instead, for each of the twelve in turn.

  only 194.5 and 304.5 hold 18 cells on their own  -> the property is per line,
                                                      and it lives in that line's
                                                      own geometry
  nothing holds it alone, only the pair does       -> the property is relational,
                                                      and it lives between two
                                                      openings

    ./runtime/python.exe tests/_scratch/wait_one.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cut_model as cm      # noqa: E402
import phase_order as po    # noqa: E402
import replay as rp         # noqa: E402
import row_walk as rw       # noqa: E402
import line_class as lc     # noqa: E402
import arc_recursion as ar  # noqa: E402


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("face 288: rows %s, %d verticals"
          % (", ".join("%.1f" % v for v in rows), len(us)))

    base = po.run(region, rows, us, set())
    nb, hb, want, xb = po.score(base)
    print("nobody waits: %d cells, %d/%d extents, %d extra" % (nb, hb, want, xb))
    print()
    print("%-8s %6s %9s %6s  %s" % ("waits", "cells", "extents", "extra", "verdict"))
    rows_out = []
    for u in us:
        regions = po.run(region, rows, us, {u})
        n, hit, wz, extra = po.score(regions)
        ok = (hit == wz and n == 18)
        rows_out.append((u, n, hit, extra, ok))
        print("%-8.1f %6d %9s %6d  %s"
              % (u, n, "%d/%d" % (hit, wz), extra, "holds 18" if ok else ""))
        sys.stdout.flush()

    pair = po.run(region, rows, us, {194.5, 304.5})
    n, hit, wz, extra = po.score(pair)
    print("\n{194.5, 304.5}: %d cells, %d/%d extents, %d extra  %s"
          % (n, hit, wz, extra, "18/18" if (n == 18 and hit == wz) else ""))

    alone = [u for u, n, hit, extra, ok in rows_out if ok]
    print("\nvertical that holds 18 cells alone: %s"
          % (["%.1f" % u for u in alone] or "none"))
    if alone:
        print("=> waiting is a per-line property; look at what the line covers.")
    else:
        print("=> waiting is relational; no single vertical can carry it.")


if __name__ == "__main__":
    main()
