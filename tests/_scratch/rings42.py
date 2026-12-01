"""Print the full ring of the cells in a u window, to see how the row cut them.

    python tests/_scratch/rings42.py 100 126
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O  # noqa: E402
import rowrange42 as R  # noqa: E402
from forgebridge import paving  # noqa: E402


def main():
    lo = float(sys.argv[1]) if len(sys.argv) > 1 else 100.0
    hi = float(sys.argv[2]) if len(sys.argv) > 2 else 126.0
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    for position, axis, vlo, vhi, ub in O.seq_window(lo105=O.ROW):
        R.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub)
    for r in regions:
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
        v0, v1 = float(pts[:, 1].min()), float(pts[:, 1].max())
        if (lo - 0.3) < u0 and u1 < (hi + 0.3) and v0 < 52.0:
            print("\ncell u %.2f-%.2f v %.2f-%.2f rings %d area %.2f  npts %d"
                  % (u0, u1, v0, v1, len(r), abs(paving._area(pts)), len(pts)))
            for k, p in enumerate(r):
                print("  ring %d n %d:" % (k, len(p["pts"])))
                for q in p["pts"]:
                    print("    %9.4f %9.4f" % (q[0], q[1]))


if __name__ == "__main__":
    main()
