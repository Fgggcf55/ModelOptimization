"""One table: the orderings tried on face 42, cells and box match each.

All five use the same `report`, so the numbers are comparable; §72.2 quoted box
22 for its own order, this prints 22 for it as well.

    python tests/_scratch/orders42.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
import rowrange42 as R  # noqa: E402
from forgebridge import paving  # noqa: E402

BOTH = (25.75, 35.25, 100.0, 126.0, 184.0, 226.0)
BELOW = (72.0, 156.0)
ABOVE = (5.75, 45.75, 65.75, 95.75, 135.7, 155.75, 185.75)
PIN = (115.75, 205.75)
ROW = 46.85
ROW2 = 51.6
ROW3 = 56.34


def seq_span(six=(1, 1, 1, 1, 1, 1), lo105=ROW3):
    """§72's order: 6 / row / 2 below / 10 above / 56.34 / 10.5 / 51.6 / pins."""
    six = [u for u, s in zip(BOTH, six) if s]
    out = [(u, "V", None, None, None) for u in six]
    out += [(ROW, "H", None, None, None)]
    out += [(u, "V", None, ROW, None) for u in BELOW]
    out += [(u, "V", ROW, None, None) for u in ABOVE + PIN]
    out += [(ROW3, "H", ROW, None, None)]
    out += [(10.5, "V", lo105, None, None)]
    out += [(ROW2, "H", ROW, None, None)]
    out += [(11.5, "H", None, ROW, None)]
    return out


def seq_window(lo105=ROW3, wide=False):
    """This round: rows carry a u window (51.6 over 100-226, 56.34 over 226-)."""
    out = [(u, "V", None, None, None) for u in BOTH]
    out += [(ROW, "H", None, None, None)]
    out += [(u, "V", None, ROW, None) for u in BELOW]
    out += [(u, "V", ROW, None, None) for u in ABOVE]
    out += [(ROW3, "H", ROW, None, None if wide else (226.0, None))]
    out += [(10.5, "V", lo105, None, None)]
    out += [(ROW2, "H", ROW, None, None if wide else (100.0, 226.0))]
    out += [(u, "V", ROW2, None, None) for u in PIN]
    out += [(11.5, "H", None, ROW, None)]
    return out


def run(seq, cells, post=None):
    regions = [CR.reference(42)[0]]
    log = []
    for position, axis, lo, hi, ub in seq:
        if post and abs(position - 10.5) < 1e-9 and axis == "V":
            lo = post
        n = R.apply_uv(regions, position, axis,
                       (lo, hi) if (lo is not None or hi is not None) else None, ub)
        if axis == "H" and position > 45:
            log.append("%s%.2f:%d" % (axis, position, n))
    return regions, log


def main():
    region, cells, cols, rows_ = CR.reference(42)
    import io
    import contextlib
    cases = [
        ("span72       ", seq_span()),
        ("span72 10.5@46.85", seq_span(lo105=ROW)),
        ("window       ", seq_window()),
        ("window 10.5@46.85", seq_window(lo105=ROW)),
        ("window 10.5@51.6 ", seq_window(lo105=ROW2)),
        ("window wide  ", seq_window(wide=True)),
    ]
    for name, seq in cases:
        regions, log = run(seq, cells)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            I.report(regions, cells)
        line = [x.strip() for x in buf.getvalue().splitlines()
                if x.strip().startswith("cells")][0]
        print("%-19s %-28s %s" % (name, " ".join(log), line))


if __name__ == "__main__":
    main()
