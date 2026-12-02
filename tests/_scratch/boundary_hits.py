"""Section 81.8: does a row have work to do iff it crosses the piece's boundary 4 times?

`openings()` asks whether a whole ring straddles the row; a vertical that cut the
ring open turns it into a notch, the notch is not a ring, and the gate then says
"nothing to do" over a piece that still has two strips of material on the line
(§81.6: 288 loses 2 cells that way).

The boundary knows better.  Walk the line at v across the piece and count how
often it meets the outline:

    plain chord across a solid piece          2  (enter, leave)      no cut
    a whole opening straddling the row        4  (enter, hole, ... ) cut
    an opening cut into a notch on the edge   2  (the line re-enters at the
                                                  notch wall, leaves at the far
                                                  side)                 no cut

So 4 means the line meets *material* in two stretches -- the row really does
divide the piece -- and 2 means one stretch, a shave that MoI does not take.
The count is read off the rings, not off `openings()`, so a notch and a hole are
told apart by the same number.

For every (row, piece) event of the three faces this prints the count next to
what the reference does there, so the rule is judged on events rather than on a
final cell total.

    ./runtime/python.exe tests/_scratch/boundary_hits.py
    ./runtime/python.exe tests/_scratch/boundary_hits.py detail    # every piece
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O42  # noqa: E402
import weld42 as W  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6


def crossings(region, v):
    """Where the line at ``v`` meets the piece's rings, as x values."""
    xs = []
    for ring in region:
        p = ring["pts"]
        n = len(p)
        for i in range(n):
            a, b = p[i], p[(i + 1) % n]
            # half open: a vertex exactly on the line counts once
            if (float(a[1]) > v) != (float(b[1]) > v):
                t = (v - float(a[1])) / (float(b[1]) - float(a[1]))
                xs.append(float(a[0]) + t * (float(b[0]) - float(a[0])))
    return sorted(xs)


def segments(xs, min_width=1e-3):
    """The material intervals the line runs through, from its boundary hits.

    A tangency gives a pair of hits a hair apart or a hair outside the piece
    ("45.8-45.8"): those are not strips, so anything thinner than ``min_width``
    is dropped before the count.
    """
    out = []
    for i in range(0, len(xs) - 1, 2):
        if xs[i + 1] - xs[i] >= min_width:
            out.append((xs[i], xs[i + 1]))
    return out


def ref_rows(cells, v, tol=0.02):
    """The u stretches over which the reference has a cell edge at ``v``."""
    spans = []
    for p in cells:
        u0, u1 = float(p[:, 0].min()), float(p[:, 0].max())
        v0, v1 = float(p[:, 1].min()), float(p[:, 1].max())
        if abs(v0 - v) < tol or abs(v1 - v) < tol:
            spans.append((u0, u1))
    spans.sort()
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + 1e-6:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def coverage(truth, u0, u1):
    """How much of ``u0-u1`` a reference edge at that v covers."""
    wid = max(u1 - u0, 1e-9)
    got = 0.0
    for a, b in truth:
        lo, hi = max(a, u0), min(b, u1)
        if hi > lo:
            got += hi - lo
    return got / wid


def events(regions, v, cells):
    """Every piece the row at ``v`` crosses, with its count and the reference."""
    truth = ref_rows(cells, v)
    out = []
    for r in regions:
        if len(r) <= 1:
            continue
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
        v0, v1 = paving._extent(r)
        if not (v0 < v - TOL and v1 > v + TOL):
            continue
        xs = crossings(r, v)
        seg = segments(xs)
        cov = coverage(truth, u0, u1)
        out.append(dict(u0=u0, u1=u1, v0=v0, v1=v1, rings=len(r) - 1,
                        n=len(xs), seg=seg, cov=cov, cut=cov > 0.9))
    out.sort(key=lambda d: d["u0"])
    return out, truth


def report(face, tag, regions, v, cells, detail=False):
    ev, truth = events(regions, v, cells)
    print("face %-4d %s row %7.2f   %2d piece(s) cross   ref spans %s"
          % (face, tag, v, len(ev),
             " ".join("%.1f-%.1f" % t for t in truth) or "-"))
    ok = 0
    for e in ev:
        pred = len(e["seg"]) >= 2
        good = pred == e["cut"]
        ok += good
        if detail or not good:
            print("    u %7.2f-%7.2f v %6.2f-%6.2f rings %d  hits %2d  cov %.2f  %s  ref %-6s %s"
                  % (e["u0"], e["u1"], e["v0"], e["v1"], e["rings"], e["n"], e["cov"],
                     " ".join("%.1f-%.1f" % s for s in e["seg"]),
                     "cut" if e["cut"] else "keep", "" if good else "  <-- MISS"))
    print("    rule 'two strips' agrees on %d/%d" % (ok, len(ev)))
    return ev


def apply_gated(regions, v, detail=False):
    """`_apply` for a row, with the boundary count standing in for the guard."""
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = paving._extent(region)
        if not (v0 < v - TOL and v1 > v + TOL):
            continue
        if len(segments(crossings(region, v))) < 2:
            continue
        left, right = paving.split(region, v, "H")
        if not left or not right:
            continue
        regions.pop(k)
        regions.extend(paving.pieces(left))
        regions.extend(paving.pieces(right))
        cut += 1
    return cut


def run_all(detail=False):
    import inter42 as I
    for face in (288, 42, 155):
        region, cells, cols, rows_ = CR.reference(face)
        regions = [region]
        if face == 42:
            seq = O42.seq_window(lo105=O42.ROW)
            seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
            at = max(k for k, t in enumerate(seq)
                     if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
            seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
            for position, axis, lo, hi, _ub in seq:
                if axis == "H":
                    n = apply_gated(regions, position)
                else:
                    n = W.apply_uv(regions, position, axis,
                                   (lo, hi) if (lo is not None or hi is not None) else None,
                                   None, False)
                print("42  %s %7.2f cut %2d -> %2d" % (axis, position, n, len(regions)))
        else:
            for position, axis, _ in paving.plan(rows_, cols):
                n = apply_gated(regions, position) if axis == "H" \
                    else paving._apply(regions, position, axis)
                print("%-3d %s %7.2f cut %2d -> %2d" % (face, axis, position, n, len(regions)))
        I.report(regions, cells)


def face42(detail=False):
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    total = [0, 0]
    for position, axis, vlo, vhi, ub in seq:
        if axis == "H":
            ev = report(42, "", regions, position, cells, detail)
            total[0] += sum(1 for e in ev if (len(e["seg"]) >= 2) == e["cut"])
            total[1] += len(ev)
        W.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                   ub, False)
    print("  face 42 total %d/%d\n" % (total[0], total[1]))


def face_plan(face, detail=False):
    region, cells, cols, rows_ = CR.reference(face)
    regions = [region]
    total = [0, 0]
    for position, axis, _ in paving.plan(rows_, cols):
        if axis == "H":
            ev = report(face, "", regions, position, cells, detail)
            total[0] += sum(1 for e in ev if (len(e["seg"]) >= 2) == e["cut"])
            total[1] += len(ev)
        paving._apply(regions, position, axis)
    print("  face %d total %d/%d\n" % (face, total[0], total[1]))


if __name__ == "__main__":
    detail = "detail" in sys.argv
    if "run" in sys.argv:
        run_all(detail)
    else:
        face_plan(288, detail)
        face42(detail)
        face_plan(155, detail)
