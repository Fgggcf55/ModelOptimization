"""Three bands for the vertical 10.5, one number each: cells and box match.

The reference has an edge at 10.5 all the way up the band (cells 5.8-10.5 and
10.5-25.8 both run 46.9-63.6), but `line_span.py` reads that edge as 56.35-63.60
only.  With band 56.34 the vertical cuts 0 pieces and the window 5.75-25.75 stays
one cell.  So which band reproduces the reference?

    python tests/_scratch/v10542.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import rowrange42 as R  # noqa: E402


def run(lo105):
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    log = []
    for position, axis, lo, hi, ub in R.sequence(False):
        if axis == "V" and abs(position - 10.5) < 1e-9:
            lo = lo105
        n = R.apply_uv(regions, position, axis,
                       (lo, hi) if (lo is not None or hi is not None) else None, ub)
        if axis == "V" and abs(position - 10.5) < 1e-9:
            log.append(n)
    return regions, cells, log


def main():
    for lo105 in (56.34, 51.6, 46.85, None):
        regions, cells, log = run(lo105)
        print("=== 10.5 band lo=%-6s cut %d" % (lo105, log[0]), end="  ")
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            R.I.report(regions, cells)
        line = buf.getvalue().splitlines()
        for x in line:
            if x.strip().startswith("cells"):
                print(x.strip())


if __name__ == "__main__":
    main()
