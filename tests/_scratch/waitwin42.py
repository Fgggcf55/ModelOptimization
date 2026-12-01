"""The verticals inside a row's window wait for that row.

§72.1 measured 185.75's span as 51.60-63.60, the same as 115.75 and 205.75: all
three start at the row 51.60 and none of them exists below it.  The order in use
(§73.4) puts 185.75 in the "above" batch before the row, which is why the column
184-185.75 comes out full height 46.85-63.60 and eats the reference's
"184-226 x 46.85-51.60" cell.

So: the verticals inside the row's u window are the ones that wait.  This script
runs that order with the weld of `weld42`, and reports the same yardstick.

    python tests/_scratch/waitwin42.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
import weld42 as W  # noqa: E402

BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
ABOVE = (5.75, 45.75, 65.75, 95.75, 135.7, 155.75)
PIN = (115.75, 185.75, 205.75)
ROW = 46.85
ROW2 = 51.6
ROW3 = 56.34
WIN = (100.0, 226.0)


def main():
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = [(u, "V", None, None, None) for u in BOTH]
    seq += [(ROW, "H", None, None, None)]
    seq += [(u, "V", None, ROW, None) for u in BELOW]
    seq += [(u, "V", ROW, None, None) for u in ABOVE]
    seq += [(ROW3, "H", ROW, None, (226.0, None))]
    seq += [(10.5, "V", ROW, None, None)]
    seq += [(ROW2, "H", ROW, None, WIN)]
    seq += [(u, "V", ROW2, None, None) for u in PIN]
    seq += [(11.5, "H", None, ROW, None)]
    for position, axis, vlo, vhi, ub in seq:
        n = W.apply_uv(regions, position, axis,
                       (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub,
                       True)
        print("%s %7.2f  u %8s-%-8s cut %2d -> %2d"
              % (axis, position, "%.2f" % ub[0] if ub and ub[0] is not None else "-inf",
                 "%.2f" % ub[1] if ub and ub[1] is not None else "inf", n, len(regions)))
    I.report(regions, cells)


if __name__ == "__main__":
    main()
