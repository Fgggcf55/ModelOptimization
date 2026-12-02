"""Section 80: of the candidate centres, which ones get used as a cut line?

§79 established that every reference line is an opening's bbox centre (47/47).
What is still open is *which* centres become lines: on the three faces there
are 11 rows used out of 18 candidate bands (7 left over), and the same question
applies to the columns.

This measures, for every candidate band (a group of openings sharing one
extent), three numbers and asks whether they separate used from unused:

  crossed   how many of the band's openings a perpendicular cut passes through
  none      how many openings in the band no cut passes through at all
  off       distance from the crossing cut to that opening's own centre line
            (the smallest such distance in the band)

    ./runtime/python.exe tests/_scratch/centre_use.py [rows|cols]
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 0.12          # a band centre "is" a reference line within this
CENTRE = 0.06       # a cut "hits the centre" within this


def bands(ops, axis):
    """Group openings that share one extent; return (lo, hi, centre, [ops])."""
    key = (lambda o: (round(o["v0"], 2), round(o["v1"], 2))) if axis == "H" \
        else (lambda o: (round(o["u0"], 2), round(o["u1"], 2)))
    out = {}
    for o in ops:
        out.setdefault(key(o), []).append(o)
    rows = []
    for (lo, hi), os_ in out.items():
        rows.append((lo, hi, 0.5 * (lo + hi), os_))
    return sorted(rows, key=lambda t: t[2])


def measure(face, axis):
    region, cells, cols, rows_ = CR.reference(face)
    ops = paving.openings(region)
    want = rows_ if axis == "H" else cols
    perp = cols if axis == "H" else rows_
    recs = []
    for lo, hi, centre, os_ in bands(ops, axis):
        used = any(abs(centre - w) < TOL for w in want)
        crossed = none = 0
        offs = []
        n_any = 0
        for o in os_:
            a0, a1 = (o["u0"], o["u1"]) if axis == "H" else (o["v0"], o["v1"])
            oc = 0.5 * (a0 + a1)
            inside = [c for c in perp if a0 + 1e-6 < c < a1 - 1e-6]
            if inside:
                crossed += 1
                n_any += len(inside)
                offs.append(min(abs(c - oc) for c in inside))
            else:
                none += 1
        recs.append(dict(face=face, lo=lo, hi=hi, centre=centre, used=used,
                         n=len(os_), crossed=crossed, none=none, hits=n_any,
                         off=min(offs) if offs else float("nan"),
                         offmax=max(offs) if offs else float("nan"),
                         span=hi - lo))
    return recs


def table(recs, axis):
    print("%-4s %7s-%-7s %7s %-6s %3s %7s %6s %7s %7s"
          % ("face", "lo", "hi", "centre", "used", "n", "crossed", "none", "off", "span"))
    for r in recs:
        print("%-4d %7.2f-%-7.2f %7.2f %-6s %3d %7d %6d %7.2f %7.2f"
              % (r["face"], r["lo"], r["hi"], r["centre"],
                 "YES" if r["used"] else "-", r["n"], r["crossed"], r["none"],
                 r["off"], r["span"]))


def separate(recs, axis, field):
    u = [r[field] for r in recs if r["used"]]
    n = [r[field] for r in recs if not r["used"]]
    if not u or not n:
        return
    u_lo, u_hi = min(u), max(u)
    n_lo, n_hi = min(n), max(n)
    overlap = not (u_hi < n_lo or n_hi < u_lo)
    print("  %-8s used %s  unused %s  -> %s"
          % (field, ("%.2f..%.2f" % (u_lo, u_hi)) if u_lo != u_hi else "%.2f" % u_lo,
             ("%.2f..%.2f" % (n_lo, n_hi)) if n_lo != n_hi else "%.2f" % n_lo,
             "OVERLAP" if overlap else "SEPARATES"))


def run(axis):
    recs = []
    for face in (288, 42, 155):
        recs += measure(face, axis)
    table(recs, axis)
    used = [r for r in recs if r["used"]]
    print("\n%d bands, %d used, %d unused" % (len(recs), len(used), len(recs) - len(used)))
    for f in ("crossed", "none", "off", "hits", "span", "n"):
        separate(recs, axis, f)

    print("\nwrong side of each single-metric threshold:")
    for f in ("crossed", "none", "off"):
        vals = sorted({round(r[f], 2) for r in recs})
        best = None
        for t in vals:
            ok = sum(1 for r in recs if (r[f] <= t) == r["used"])
            if best is None or ok > best[0]:
                best = (ok, t)
        print("  %-8s best split at %6.2f -> %d of %d right"
              % (f, best[1], best[0], len(recs)))


def main():
    axis = "V" if (len(sys.argv) > 1 and sys.argv[1] == "cols") else "H"
    print("=== %s centres vs %s cuts ==="
          % ("row (v)" if axis == "H" else "column (u)",
             "vertical" if axis == "H" else "horizontal"))
    run(axis)


if __name__ == "__main__":
    main()
