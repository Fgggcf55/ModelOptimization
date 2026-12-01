"""Dump every region of the best §73 order, with each ring's box and area.

    python tests/_scratch/dump42cells.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import diag42_area as A  # noqa: E402
import orders42 as O  # noqa: E402
import rowrange42 as R  # noqa: E402
from forgebridge import paving  # noqa: E402


def main():
    region, cells, cols, rows_ = CR.reference(42)
    seq = O.seq_window(lo105=O.ROW)
    regions = [region]
    for position, axis, lo, hi, ub in seq:
        R.apply_uv(regions, position, axis,
                   (lo, hi) if (lo is not None or hi is not None) else None, ub)
    print("cells", len(regions), "ref", len(cells))
    rows = []
    for r in regions:
        outer = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        rows.append((round(float(outer[:, 0].min()), 2), round(float(outer[:, 0].max()), 2),
                     round(float(outer[:, 1].min()), 2), round(float(outer[:, 1].max()), 2),
                     len(r), abs(paving._area(outer))))
    for b in sorted(rows):
        print("u %8.2f-%8.2f  v %6.2f-%6.2f  rings %d  area %9.2f" % b)
    print("\nref boxes")
    for c in sorted(cells, key=lambda p: (float(p[:, 1].min()), float(p[:, 0].min()))):
        print("u %8.2f-%8.2f  v %6.2f-%6.2f  area %9.2f"
              % (float(c[:, 0].min()), float(c[:, 0].max()),
                 float(c[:, 1].min()), float(c[:, 1].max()), abs(paving._area(c))))
    print("ref total %.2f" % A.areas(cells).__len__())
    print("ref sum %.2f  ours sum %.2f" % (sum(abs(paving._area(c)) for c in cells),
                                           sum(abs(paving._area(max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"])) for r in regions)))


if __name__ == "__main__":
    main()
