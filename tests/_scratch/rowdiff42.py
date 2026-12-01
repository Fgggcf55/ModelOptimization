"""Section 76.7: what differs between 51.6 at 100-126 and at 226-261.5?

The reference cuts row 51.6 only across u 100-226.  Two of the three pieces the
row meets look locally alike -- 100-126 and 184-226 are cut, 226-261.5 is not --
and 226-261.5 even carries the same 10.5 gap plus a wider 6.25 strip.

This script walks face 42 up to the row and prints, per piece that the row
crosses, the material intervals along v=51.6 and the openings that touch them.
Then the same for row 56.34.

    python tests/_scratch/rowdiff42.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import derive42 as D  # noqa: E402
import orders42 as O  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402


def boxof(region):
    pts = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    return (round(float(pts[:, 0].min()), 2), round(float(pts[:, 0].max()), 2),
            round(float(pts[:, 1].min()), 2), round(float(pts[:, 1].max()), 2))


def cross_at(region, v):
    """Material intervals along the line at height ``v`` (crossings paired)."""
    hits = []
    for ring in region:
        pts = ring["pts"]
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if (a[1] - v) * (b[1] - v) < 0:
                t = (v - a[1]) / (b[1] - a[1])
                hits.append(float(a[0] + t * (b[0] - a[0])))
    hits.sort()
    return [(round(hits[i], 2), round(hits[i + 1], 2))
            for i in range(0, len(hits) - 1, 2)]


def holes_in(region, v):
    """Openings of this piece whose v range contains the line."""
    out = []
    for o in paving.openings(region):
        if o["v0"] + 1e-6 < v < o["v1"] - 1e-6:
            out.append((round(o["u0"], 2), round(o["u1"], 2),
                        round(o["v0"], 2), round(o["v1"], 2)))
    return out


def snapshot(regions, v):
    print("=== row %.2f  (%d pieces)" % (v, len(regions)))
    for r in sorted(regions, key=lambda x: boxof(x)[0]):
        b = boxof(r)
        if b[2] > v or b[3] < v:
            continue
        segs = cross_at(r, v)
        hs = holes_in(r, v)
        print("  piece u %7.2f-%7.2f v %6.2f-%6.2f  segs %d  holes %d"
              % (b + (len(segs), len(hs))))
        print("      segs  %s" % " ".join("%.2f-%.2f(%.2f)" % (a, c, c - a)
                                          for a, c in segs))
        print("      holes %s" % " ".join("%.2f-%.2f v%.2f-%.2f" % h for h in hs))
        # is the left/right wall a plate edge or a vertical cut?
        for side, x in (("left", b[0]), ("right", b[1])):
            near = sorted(set(round(u, 2) for u in VERT if abs(u - x) < 0.02))
            kind = "plate" if x < 0.02 or x > 261.48 else ("V%s" % near if near else "?")
            print("      %s  %7.2f  %s" % (side, x, kind))


def main():
    region, cells, cols, rows_ = CR.reference(42)
    global VERT
    VERT = list(cols)
    feat = D.features(region, cols, rows_)

    def key(pos, axis):
        return min((k for k in feat if k[0] == axis),
                   key=lambda k: abs(k[1] - float(pos)))

    seq = O.seq_window(lo105=O.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))
    regions = [region]
    done = set()
    for pos, axis, vlo, vhi, ub in seq:
        if axis == "H" and pos in (51.6, 56.34) and pos not in done:
            snapshot(regions, pos)
            done.add(pos)
        tied = [(round(o["u0"], 3), round(o["u1"], 3),
                 round(o["v0"], 3), round(o["v1"], 3)) for _, o in feat[key(pos, axis)]]
        if axis == "V":
            D.apply_rule(regions, pos, axis, tied, "any")
        else:
            W.apply_uv(regions, pos, axis,
                       (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub,
                       False)
    print("final %d pieces" % len(regions))


VERT = []

if __name__ == "__main__":
    main()
