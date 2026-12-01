"""Does each short vertical buy exactly one cell?

On face 288 the answer is yes: full-height verticals plus the exact row spans give
16 cells and the reference has 18, and the two verticals that stop at the upper row
are exactly the difference.  If that holds across the ladder, then the cell count
is fully explained by *which* verticals stop, and the one open question stays one
question instead of two.

The ladder's own .obj meshes supply the stop-set (tests/_scratch/pick.py reads a
cell edge shared by two cells as a drawn line), so this compares three numbers per
rung: MoI's cell count, what full-height verticals give, and how many verticals
the mesh shows as short.

    ./runtime/python.exe tests/_scratch/short_law.py
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import line_class as lc  # noqa: E402
import pick  # noqa: E402
import row_walk as rw  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
FLOOR, TOP = 1.5, 75.0


def main():
    data = json.load(open(LADDER))
    print("  %-4s %4s %6s %5s  %s" % ("k", "MoI", "full", "short", "short u (288 frame)"))
    bad = 0
    for k in range(1, 25):
        e = data.get("k_%02d" % k)
        if e is None:
            continue
        region = rw.first_k(ar.load(288), k)
        boxes = lc.openings(region)
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        rows = tuple(sorted(75.0 - v for v in e["v"] if 1e-6 < v < 73.5 - 1e-6))

        tops = dict.fromkeys(us, TOP)
        n_full = ex.count(boxes, us, tops, rows)

        polys = pick.plane_polys(pick.ORACLE / ("k_%02d.obj" % k))
        vert, _ = pick.edges(polys)
        lo = min(q[:, 1].min() for q in polys)
        hi = max(q[:, 1].max() for q in polys)
        short = [u for u, a, b in pick.by_line(vert)
                 if not (a - lo < 0.6 and hi - b < 0.6)]
        short_288 = sorted(round(u + 246.4, 1) for u in short)

        ok = n_full + len(short) == e["cells"]
        bad += 0 if ok else 1
        print("  %-4d %4d %6d %5d  %s%s"
              % (k, e["cells"], n_full, len(short),
                 " ".join("%.1f" % u for u in short_288) or "-",
                 "" if ok else "   <-- %d + %d != %d" % (n_full, len(short), e["cells"])))
    print("\n  cells == full + short on %d of 24 rungs" % (24 - bad))


if __name__ == "__main__":
    main()
