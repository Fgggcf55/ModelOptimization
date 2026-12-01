"""Is the wait set a function of the row segmentation?

Section 61 left one link open: openings get crossed, the ones that cannot be
crossed get closed by a row, and the verticals' order decides which strips
exist when the row is cut.  That last link is a choice only if nothing else
pins it down.

But the row segmentation is observable, and it is a function of the wait set:
with nobody waiting, the row at 55.8 runs 234.5-278 and 304.5-344.5; with
{194.5, 304.5} waiting it runs 164.5-222 and 234.5-344.5, which is exactly what
MoI exports.  So sweep all 4096 and ask how many wait sets reproduce the
observed segmentation, and whether the answer is one.

Rows are keyed by their distance from the nearer plate edge, which is the same
number in MoI's frame and ours (the export measures v downwards, we measure it
upwards, and the plate is 73.5 tall either way).

    python tests/_scratch/rowmatch.py
"""
import json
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

REF_OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
STORE = "D:/moi_capture/_oracle/rowmatch.json"


def read(boxes):
    """({depth-of-row: segments}, {deferred verticals}) -- frame independent."""
    vs, hs = vcover.spans_of(boxes)
    floor = min(b[2] for b in boxes)
    top = max(b[3] for b in boxes)
    rows = {}
    for y, iv in hs:
        key = round(min(y - floor, top - y), 1)
        rows[key] = [tuple(round(t, 1) for t in s) for s in iv]
    return rows, {round(x, 1) for x, _, full in vs if not full}


def main():
    want_rows, want_def = read(vcover.cells(REF_OBJ))
    print("MoI  rows %s" % want_rows)
    print("MoI  deferred %s" % sorted(want_def))
    print()

    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("engine rows %s" % [round(v, 2) for v in rows])
    print("engine verticals %s" % ["%.1f" % u for u in us])
    print()

    hits, seen, t0 = [], {}, time.time()
    for mask in range(1 << len(us)):
        wait = {us[j] for j in range(len(us)) if (mask >> j) & 1}
        bb = [rp.box(c) for c in po.run(region, rows, us, wait)]
        got_rows, got_def = read(bb)
        key = (tuple((v, tuple(s)) for v, s in sorted(got_rows.items())),
               tuple(sorted(got_def)))
        seen[key] = seen.get(key, 0) + 1
        if got_rows == want_rows and got_def == want_def:
            hits.append(sorted(wait))
    dt = time.time() - t0
    print("%d subsets, %d distinct (rows, deferred) outcomes, %.0fs"
          % (1 << len(us), len(seen), dt))
    print()
    print("wait sets that reproduce MoI's rows AND deferred set: %d" % len(hits))
    for w in hits:
        print("   %s" % (" ".join("%.1f" % x for x in w) or "-"))
    print()
    print("most common outcomes:")
    for key, n in sorted(seen.items(), key=lambda kv: -kv[1])[:4]:
        rr = {v: s for v, s in key[0]}
        print("   %4d subsets  rows %s  deferred %s"
              % (n, rr, ["%.1f" % x for x in key[1]]))

    with open(STORE, "w", encoding="utf-8") as fh:
        json.dump({"MoI": {"rows": {str(k): [list(s) for s in v] for k, v in want_rows.items()},
                           "deferred": sorted(want_def)},
                   "hits": [{"wait": w} for w in hits],
                   "distinct": len(seen)}, fh, indent=1)

    regs = po.run(region, rows, us, {194.5, 304.5})
    print()
    print("{194.5,304.5}: %d cells, %d/18 boxes"
          % (len(regs), len({rp.box(c) for c in regs} & rp.ref_boxes())))


if __name__ == "__main__":
    main()
