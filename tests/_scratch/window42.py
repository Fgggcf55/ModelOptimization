"""Why does the 184-185.75 column survive the 51.60 row?

Print every piece's box before the row, whether `apply_uv` would take it (band +
u window), and the result of the split.

    python tests/_scratch/window42.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O  # noqa: E402
import rowrange42 as R  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402


def boxes_of(regions):
    out = []
    for r in regions:
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        out.append((round(float(pts[:, 0].min()), 2), round(float(pts[:, 0].max()), 2),
                    round(float(pts[:, 1].min()), 2), round(float(pts[:, 1].max()), 2)))
    return sorted(out)


def main():
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, vlo, vhi, ub in O.seq_window(lo105=O.ROW):
        if axis == "H" and abs(position - 51.6) < 1e-9:
            print("before H 51.60, %d pieces" % len(regions))
            for b in boxes_of(regions):
                hit = ub is None or (b[0] >= ub[0] - 1e-6 and b[1] <= ub[1] + 1e-6)
                vok = vlo is None or b[2] >= vlo - 1e-6
                print("   u %7.2f-%7.2f v %6.2f-%6.2f   u-window %s  band %s"
                      % (b + (hit, vok)))
            for k, r in enumerate(regions):
                pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
                if abs(float(pts[:, 0].min()) - 184.0) < 0.1:
                    left, right = paving.split(r, 51.6, "H")
                    print("   split of the 184 column: left %d right %d"
                          % (len(left), len(right)))
                    for side, name in ((left, "L"), (right, "R")):
                        print("     ", name, boxes_of([side]))
        W.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub, True)


if __name__ == "__main__":
    main()
