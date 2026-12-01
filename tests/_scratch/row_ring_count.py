"""Section 77.7: does a row ever cut through a piece that still holds a whole ring?

Section 77 found the row gate is not one rule: face 288's 15.7 row cuts straight
through the middle of a 13.4-tall slot band, while face 42's 51.6 row refuses to
do the same to a 9.5 square band.  This script prints, at the moment every row is
applied, each piece the row crosses with three numbers:

    rings      complete openings still inside the piece
    strad      of those, how many the row passes through (v0 < v < v1)
    above      of those, how many lie wholly above the row

plus the two gate verdicts used in section 77 (``edge`` = the piece's right side
is the plate's right side) and the measured window, so every piece can be read
against every candidate rule at once.

    python tests/_scratch/row_ring_count.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cross_row as CR  # noqa: E402
import derive42 as D  # noqa: E402
import orders42 as O  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6
UMIN, UMAX = 0.0, 261.5


def rings_of(piece):
    outer = max(piece, key=lambda r: abs(paving._area(r["pts"])))
    out = []
    for r in piece:
        if r is outer:
            continue
        p = r["pts"]
        out.append((float(p[:, 0].min()), float(p[:, 0].max()),
                    float(p[:, 1].min()), float(p[:, 1].max())))
    return out


def table(regions, v, umax=UMAX, window=None, tag=""):
    rows = []
    for r in regions:
        if len(r) <= 1:
            continue
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
        v0, v1 = paving._extent(r)
        if not (v0 < v - TOL and v1 > v + TOL):
            continue
        rings = rings_of(r)
        strad = [b for b in rings if b[2] < v - TOL and b[3] > v + TOL]
        above = [b for b in rings if b[2] > v + TOL]
        by_window = window is None or (
            (window[0] is None or u0 > window[0] - 1e-6)
            and (window[1] is None or u1 < window[1] + 1e-6))
        rows.append((u0, u1, v0, v1, len(rings), strad, above,
                     u1 > umax - 0.02, by_window))
    rows.sort()
    cut = sum(1 for r in rows if r[8])
    print("%s v %.2f  %d pieces crossing, %s"
          % (tag, v, len(rows), "window cuts %d" % cut if window else "no window"))
    print("      %-19s %-13s %5s %5s %5s  %-5s %-6s %s"
          % ("u", "v", "rings", "strad", "above", "edge", "window", "straddling sizes"))
    for u0, u1, v0, v1, n, st, ab, edge, win in rows:
        print("      %7.2f-%7.2f %6.2f-%6.2f %5d %5d %5d  %-5s %-6s %s"
              % (u0, u1, v0, v1, n, len(st), len(ab),
                 "yes" if edge else "-", "cut" if win else "-",
                 " ".join("%.1fx%.1f" % (s[1] - s[0], s[3] - s[2]) for s in st) or "-"))
    return rows


def face288():
    import t16_paving as T
    region = ar.load(288)
    rows_ = paving.rows(region, T.VERTICALS)
    print("face 288  rows %s" % ["%.2f" % v for v in rows_])
    regions = [region]
    for pos, axis, _ in paving.plan(rows_, T.VERTICALS, T.WAIT):
        if axis == "H":
            table(regions, pos, umax=425.0, tag="288")
        paving._apply(regions, pos, axis)
    print("  -> %d cells" % len(regions))


def face42():
    region, cells, cols, rows_ = CR.reference(42)
    feat = D.features(region, cols, rows_)
    seq = O.seq_window(lo105=O.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))

    def key(pos, axis):
        return min((k for k in feat if k[0] == axis),
                   key=lambda k: abs(k[1] - float(pos)))

    print("\nface 42   rows %s" % ["%.2f" % v for v in rows_])
    regions = [region]
    for pos, axis, vlo, vhi, ub in seq:
        tied = [(round(o["u0"], 3), round(o["u1"], 3),
                 round(o["v0"], 3), round(o["v1"], 3)) for _, o in feat[key(pos, axis)]]
        if axis == "V":
            D.apply_rule(regions, pos, axis, tied, "any")
        else:
            win = ub if ub and ub[0] is not None else None
            table(regions, pos, window=win, tag="42")
            W.apply_uv(regions, pos, axis,
                       (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub,
                       False)
    print("  -> %d cells" % len(regions))


if __name__ == "__main__":
    face288()
    face42()
