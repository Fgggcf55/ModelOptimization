"""Section 75.6: is a line's span the span of the opening it was chosen for?

`span42.py` and `orders42.py` gave every line a band (a v range) and every row a
u window, both read off the reference cells.  That is measurement, not
derivation: the numbers 100, 226 and "185.75 starts at 51.60" cannot go into the
product as constants.

This script asks the one question that would make them derivable:

    a cut is made for a feature.  Is the cut applied only to the pieces that
    still hold that feature whole?

Face 42's 115.75 / 185.75 / 205.75 sit at the centre of a 1.6 pin whose v band
is 55.5-57.1.  Until the 51.6 row is cut, that pin sits inside a piece that
spans 46.85-63.6, so the vertical would run the whole height.  After it, the pin
is inside the upper piece only -- so the vertical starts at 51.6.  That is the
measured span, but here it would be a consequence.

    python tests/_scratch/derive42.py features   # each line and what it sits on
    python tests/_scratch/derive42.py rule       # run the order under the rule
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
import orders42 as O  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 0.12          # a line within this of an edge/centre is "on" that edge


def boxes(region):
    return [(round(o["u0"], 3), round(o["u1"], 3), round(o["v0"], 3), round(o["v1"], 3))
            for o in paving.openings(region)]


def features(region, verticals, rows_):
    """Which openings each line sits on: edge, centre, or nothing."""
    out = {}
    for u in verticals:
        hits = []
        for o in paving.openings(region):
            eu = (o["u0"], 0.5 * (o["u0"] + o["u1"]), o["u1"])
            du = min(abs(u - e) for e in eu)
            if du <= TOL:
                hits.append((du, o))
        out[("V", float(u))] = hits
    for v in rows_:
        hits = []
        for o in paving.openings(region):
            ev = (o["v0"], 0.5 * (o["v0"] + o["v1"]), o["v1"])
            dv = min(abs(v - e) for e in ev)
            if dv <= TOL:
                hits.append((dv, o))
        out[("H", float(v))] = hits
    return out


def show_features():
    region, cells, cols, rows_ = CR.reference(42)
    feat = features(region, cols, rows_)
    print("face 42: %d verticals, %d rows, %d openings"
          % (len(cols), len(rows_), len(paving.openings(region))))
    for (axis, p), hits in feat.items():
        if not hits:
            print("  %s %7.2f  --  no opening within %.2f" % (axis, p, TOL))
            continue
        parts = []
        for d, o in sorted(hits, key=lambda h: h[0]):
            parts.append("%.2f-%.2f v %.2f-%.2f (%.3f)"
                         % (o["u0"], o["u1"], o["v0"], o["v1"], d))
        print("  %s %7.2f  %d: %s" % (axis, p, len(hits), "  ".join(parts)))


def holds_whole(piece, target):
    """Does ``piece`` still hold this opening as a ring of its own?"""
    for b in boxes(piece):
        if (abs(b[0] - target[0]) < 1e-3 and abs(b[1] - target[1]) < 1e-3
                and abs(b[2] - target[2]) < 1e-3 and abs(b[3] - target[3]) < 1e-3):
            return True
    return False


def apply_rule(regions, position, axis, tied, mode="any"):
    """Cut only the pieces that still hold one of the tied openings whole."""
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        if mode == "any":
            ok = any(holds_whole(region, t) for t in tied)
        else:
            ok = all(holds_whole(region, t) for t in tied)
        if not ok:
            continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def run_rule(mode="any", rows_geometric=False):
    """``mode`` = any|all for the verticals; rows keep their measured extent
    unless ``rows_geometric`` is set, in which case they use the same test."""
    region, cells, cols, rows_ = CR.reference(42)
    feat = features(region, cols, rows_)
    seq = O.seq_window(lo105=O.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))
    regions = [region]
    print("verticals: feature rule (%s); rows: %s"
          % (mode, "feature rule" if rows_geometric else "measured band/window"))
    for position, axis, vlo, vhi, ub in seq:
        key = min((k for k in feat if k[0] == axis),
                  key=lambda k: abs(k[1] - float(position)))
        tied = [o for _, o in feat[key]]
        tied = [(round(o["u0"], 3), round(o["u1"], 3),
                 round(o["v0"], 3), round(o["v1"], 3)) for o in tied]
        if axis == "V":
            n = apply_rule(regions, position, axis, tied, mode)
        elif rows_geometric:
            n = apply_rule(regions, position, axis, tied, mode)
        else:
            vband = (vlo, vhi) if (vlo is not None or vhi is not None) else None
            n = W.apply_uv(regions, position, axis, vband, ub, False)
        print("  %s %7.2f  tied %2d  cut %2d -> %2d" % (axis, position, len(tied), n,
                                                       len(regions)))
    I.report(regions, cells)


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "features"
    if what == "features":
        show_features()
    else:
        run_rule(sys.argv[2] if len(sys.argv) > 2 else "any",
                 len(sys.argv) > 3 and sys.argv[3] == "rows")


if __name__ == "__main__":
    main()
