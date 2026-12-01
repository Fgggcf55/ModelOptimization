"""A wait set is right when the rows it produces are the rows it needs.

line_class.row_spans answers "where must a row go, given which verticals exist
at that depth": an opening that straddles the depth and is not split by any
vertical there has to be cut by the row, so the row runs over its gap.

That gives a self-consistency test nobody has tried, and it costs nothing:

  1. decompose with a candidate wait set,
  2. read the resulting vertical extents out of the cells,
  3. recompute the required row segments with those extents,
  4. require that they equal the segments actually produced.

On face 288 the answer {194.5, 304.5} passes: at 55.8 the two short verticals
no longer bound, the gaps become 164.5-222 and 234.5-344.5, and a slot and a
circle sit whole inside them, so both segments are required -- and both are cut.
"Nobody waits" fails: it cuts 304.5-344.5 at 55.8, which nothing requires.

So sweep all 4096 and count the fixed points.

    python tests/_scratch/selfcons.py
"""
import sys
import time

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import phase_order as po  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402
import vcover  # noqa: E402

WANT = {194.5, 304.5}
TOL = 0.5


def segments(intervals):
    return sorted((round(a, 1), round(b, 1)) for a, b in intervals)


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("verticals %s" % ["%.1f" % u for u in us])
    print("rows      %s" % [round(v, 2) for v in rows])
    print()

    fixed, t0 = [], time.time()
    detail = {}
    for mask in range(1 << len(us)):
        wait = {us[j] for j in range(len(us)) if (mask >> j) & 1}
        cells = po.run(region, rows, us, wait)
        vs, hs = vcover.spans_of([rp.box(c) for c in cells])
        ext = {round(x, 1): (iv[0][0], iv[-1][1]) for x, iv, _ in vs}
        verts = [(u, *ext.get(round(u, 1), (1.5, 75.0))) for u in us]
        got = {}
        for y, iv in hs:
            got[round(y, 2)] = segments(iv)
        ok = True
        why = []
        for v in rows:
            near = [y for y in got if abs(y - v) < TOL]
            actual = got[near[0]] if near else []
            need = segments(lc.row_spans(boxes, verts, v))
            if actual != need:
                ok = False
                why.append((v, need, actual))
        if ok:
            fixed.append(sorted(wait))
            detail[tuple(sorted(wait))] = (len(cells), why)
    print("4096 subsets in %.0fs" % (time.time() - t0))
    print()
    print("self-consistent wait sets: %d" % len(fixed))
    for w in fixed:
        n = detail[tuple(w)][0]
        print("   %-38s %2d cells  %s"
              % (" ".join("%.1f" % x for x in w) or "-", n,
                 "== the answer" if set(w) == WANT else ""))
    print()
    ref = tuple(sorted(WANT))
    print("the answer is in the fixed points: %s" % (ref in [tuple(w) for w in fixed]))
    if ref not in [tuple(w) for w in fixed]:
        cells = po.run(region, rows, us, WANT)
        vs, hs = vcover.spans_of([rp.box(c) for c in cells])
        ext = {round(x, 1): (iv[0][0], iv[-1][1]) for x, iv, _ in vs}
        verts = [(u, *ext.get(round(u, 1), (1.5, 75.0))) for u in us]
        for y, iv in hs:
            print("   row %.2f actual %s" % (y, segments(iv)))
        for v in rows:
            print("   row %.2f needs  %s" % (v, segments(lc.row_spans(boxes, verts, v))))


if __name__ == "__main__":
    main()
