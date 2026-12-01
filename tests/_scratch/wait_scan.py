"""All 4096 wait-sets, scored by extents instead of by cell count.

Section 53.3 swept the 4096 subsets and looked at cell count: 4096 of them, and
a large number reach 18 cells.  Section 59 found out why that judgement is
useless -- seven of the twelve verticals reach 18 cells on their own -- and that
the extents do carry a gradient: 194.5 alone 16/18, 304.5 alone 15/18, the pair
18/18.  So the sweep has to be redone with the extents as the objective.

That turns "which subset" into a landscape question:

  single peak        -> the extents are a sum of per-line contributions and the
                        number 16 / 15 / 18 can be read off each line
  flat or multi-peak -> the pair is not two halves of one count, and the search
                        for a rule has to move somewhere else again

    ./runtime/python.exe tests/_scratch/wait_scan.py
    ./runtime/python.exe tests/_scratch/wait_scan.py --by-size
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


def main():
    by_size = "--by-size" in sys.argv

    # phase_order.score re-reads the reference STEP on every call (220 ms), which
    # is fine for six cases and fatal for 4096.  Cache it here instead of editing
    # replay: the number of reference boxes does not change during a sweep.
    want = rp.ref_boxes()

    def score(regions):
        ours = {rp.box(r) for r in regions}
        return len(regions), len(ours & want), len(want), len(ours - want)

    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("face 288: %d verticals, rows %s"
          % (len(us), ", ".join("%.1f" % v for v in rows)))

    results = []
    for mask in range(1 << len(us)):
        defer = {us[i] for i in range(len(us)) if mask >> i & 1}
        regions = po.run(region, rows, us, defer)
        cells, hit, _, extra = score(regions)
        results.append((hit, extra, cells, frozenset(defer)))

    best_hit = max(r[0] for r in results)
    best = [r for r in results if r[0] == best_hit and r[1] == 0]
    print("\nbest extents over all 4096: %d/%d, %d set(s) reach it"
          % (best_hit, len(want), len(best)))
    for hit, extra, cells, defer in best:
        print("  cells %2d  waits %s"
              % (cells, ", ".join("%.1f" % u for u in sorted(defer)) or "-"))

    hist = {}
    for hit, _, _, _ in results:
        hist[hit] = hist.get(hit, 0) + 1
    print("\nhit  count")
    for k in sorted(hist):
        print("%3d %6d" % (k, hist[k]))

    print("\nsize  best-hit  mean-hit  count")
    for k in range(len(us) + 1):
        group = [r for r in results if len(r[3]) == k]
        if not group:
            continue
        print("%4d %9d %9.2f %6d"
              % (k, max(r[0] for r in group),
                 sum(r[0] for r in group) / len(group), len(group)))

    if by_size:
        print("\nper vertical: hit when it waits alone, and contribution to the pair")
        pair = {194.5, 304.5}
        base = dict((u, [r for r in results if r[3] == frozenset([u])][0][0])
                    for u in us)
        both = [r for r in results if r[3] == frozenset(pair)][0][0]
        print("%-8s %6s %12s" % ("waits", "alone", "pair-minus-it"))
        for u in us:
            minus = [r for r in results if r[3] == frozenset(pair - {u})][0][0]
            print("%-8.1f %6d %12d" % (u, base[u], both - minus))

    late = [r for r in results if r[0] == best_hit and r[1] > 0]
    if late:
        print("\n%d set(s) tie the best hit but leave extra boxes behind"
              % len(late))


if __name__ == "__main__":
    main()
