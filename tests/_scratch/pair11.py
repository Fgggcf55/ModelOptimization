"""Section 83.4: two pieces with the same local shape, opposite verdicts.

    face 42, row 51.60, piece u 45.75-65.75   one ring, one material stretch  -> keep
    face 288, row 55.80, piece u 304.50-344.50 one ring, one material stretch -> cut

Both are "C" pieces: the line enters through a hole that opens on the piece's
left edge and leaves through the right edge.  If the two differ in any local
number -- how deep the opening reaches in, how wide it is, how much material is
left -- that number is the gate.  If they do not, the family is closed and the
difference has to be history.

Prints, for each piece, every ring's uv box, the line's material stretches, and
the opening that produces the single stretch (its u span, its depth into the
piece, and the two thicknesses of material above / below it).

    ./runtime/python.exe tests/_scratch/pair11.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import cross_row as CR  # noqa: E402
import orders42 as O42  # noqa: E402
import weld42 as W  # noqa: E402
import boundary_hits as B  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6


def replay42(target_v, target_u):
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    for position, axis, vlo, vhi, ub in seq:
        if axis == "H" and abs(position - target_v) < 1e-9:
            for k in list(regions):
                pts = max(k, key=lambda x: abs(paving._area(x["pts"])))["pts"]
                u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
                v0, v1 = paving._extent(k)
                if not (v0 < target_v < v1 and abs(u0 - target_u) < 0.01):
                    continue
                return k
        W.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                   ub, False)
    return None


def replay_plan(face, target_v, target_u):
    region, cells, cols, rows_ = CR.reference(face)
    regions = [region]
    for position, axis, _ in paving.plan(rows_, cols):
        if axis == "H" and abs(position - target_v) < 1e-9:
            for k in list(regions):
                pts = max(k, key=lambda x: abs(paving._area(x["pts"])))["pts"]
                u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
                v0, v1 = paving._extent(k)
                if not (v0 < target_v < v1 and abs(u0 - target_u) < 0.01):
                    continue
                return k
        paving._apply(regions, position, axis)
    return None


def show(tag, piece, v):
    if piece is None:
        print("%s: piece not found" % tag)
        return
    pts = max(piece, key=lambda x: abs(paving._area(x["pts"])))["pts"]
    u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
    p0, p1 = paving._extent(piece)
    print("\n%s" % tag)
    print("  piece  u %8.2f-%8.2f  v %7.2f-%7.2f   rings %d"
          % (u0, u1, p0, p1, len(piece) - 1))
    for ring in piece[1:]:
        q = ring["pts"]
        ru0, ru1 = float(q[:, 0].min()), float(q[:, 0].max())
        rv0, rv1 = float(q[:, 1].min()), float(q[:, 1].max())
        inside_u = min(ru1, u1) - max(ru0, u0)
        print("    ring u %8.2f-%8.2f v %7.2f-%7.2f   w %6.2f h %5.2f"
              "   inside-u %6.2f   above %5.2f  below %5.2f"
              % (ru0, ru1, rv0, rv1, ru1 - ru0, rv1 - rv0, inside_u,
                 p1 - rv1, rv0 - p0))
    xs = B.crossings(piece, v)
    print("    line at v=%.2f hits %d  at %s" % (v, len(xs),
                                                 " ".join("%.2f" % x for x in xs)))
    print("    material %s" % " ".join("%.2f-%.2f" % s
                                       for s in B.segments(xs)))


def main():
    show("42  row 51.60  piece 45.75-65.75",
         replay42(51.60, 45.75), 51.60)
    show("288 row 55.80  piece 304.50-344.50",
         replay_plan(288, 55.80, 304.50), 55.80)


if __name__ == "__main__":
    main()
