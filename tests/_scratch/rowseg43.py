"""Section 83: every (row, piece) event of the three faces, including the pieces
that hold no ring at all.

`boundary_hits.events()` skips a piece whose ring list is only the outline
(`len(r) <= 1`), which is right for a gate that asks "does an opening straddle
the row" -- but 288's row 55.80 crosses exactly such a piece, and the reference
cuts it (§82.3).  So the event set used to judge a rule has to contain those
pieces too, otherwise a rule can score 4/4 by accident.

For each event this prints the material stretches the row runs through, how many
there are, the total length, the biggest hole-free run, and what the reference
does there.  Then it scores the candidate rules on the whole event set.

    ./runtime/python.exe tests/_scratch/rowseg43.py
    ./runtime/python.exe tests/_scratch/rowseg43.py 42      # one face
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


def all_pieces(regions, v):
    """Every piece whose v extent straddles ``v``, ring-less ones included."""
    out = []
    for r in regions:
        if not r:
            continue
        v0, v1 = paving._extent(r)
        if not (v0 < v - TOL and v1 > v + TOL):
            continue
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
        xs = B.crossings(r, v)
        seg = B.segments(xs)
        out.append(dict(u0=u0, u1=u1, v0=v0, v1=v1, rings=len(r) - 1,
                        hits=len(xs), seg=seg,
                        total=sum(b - a for a, b in seg),
                        widest=max([b - a for a, b in seg] or [0.0]),
                        width=(max(xs) - min(xs)) if xs else 0.0))
    out.sort(key=lambda d: d["u0"])
    return out


def event_row(face, tag, regions, v, cells, out):
    truth = B.ref_rows(cells, v)
    ev = all_pieces(regions, v)
    print("face %-4d %s row %7.2f   %2d piece(s)   ref %s"
          % (face, tag, v, len(ev),
             " ".join("%.1f-%.1f" % t for t in truth) or "-"))
    for e in ev:
        cov = B.coverage(truth, e["u0"], e["u1"])
        e["cut"] = cov > 0.9
        e["cov"] = cov
        flag = "" if (len(e["seg"]) >= 2) == e["cut"] else "   <-- strips"
        print("    u %7.2f-%7.2f  v %6.2f-%6.2f  rings %d  hits %2d  strips %d"
              "  len %5.1f  widest %5.1f  ref %-5s%s"
              % (e["u0"], e["u1"], e["v0"], e["v1"], e["rings"], e["hits"],
                 len(e["seg"]), e["total"], e["widest"],
                 "cut" if e["cut"] else "keep", flag))
        out.append(e)
    print()


def rule3(e, tol=1e-6):
    """Cut iff the piece holds a ring and the line either meets material twice or
    meets it once across the piece's whole width there.

    One stretch that stops short of the piece's width means a hole takes up part
    of the line -- a "C" -- and MoI leaves that alone (face 42, row 51.60, the
    piece 45.75-65.75: 10.5 of material in a 20 wide piece).  One stretch that
    *is* the whole width is a plain chord and gets cut (288, row 55.80, the
    304.50-344.50 piece is 9.8 wide there and the reference cuts it).
    """
    if e["rings"] < 1:
        return False
    if len(e["seg"]) >= 2:
        return True
    if not e["seg"]:
        return False
    return abs(e["seg"][0][1] - e["seg"][0][0] - e["width"]) < 1e-3


def score(out, tag):
    n = len(out)
    r1 = sum(1 for e in out if (len(e["seg"]) >= 2) == e["cut"])
    r3 = sum(1 for e in out if rule3(e) == e["cut"])
    print("%-28s events %2d   strips>=2 : %2d/%2d   ring+chord : %2d/%2d"
          % (tag, n, r1, n, r3, n))
    for e in out:
        if rule3(e) != e["cut"]:
            print("      miss u %7.2f-%7.2f v %6.2f  rings %d strips %d width %5.1f"
                  "  ref %s" % (e["u0"], e["u1"], e["v0"], e["rings"],
                                len(e["seg"]), e["width"],
                                "cut" if e["cut"] else "keep"))
    return r1, r3


def face42(out):
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = O42.seq_window(lo105=O42.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O42.ROW2, None, None))
    for position, axis, vlo, vhi, ub in seq:
        if axis == "H":
            event_row(42, "", regions, position, cells, out)
        W.apply_uv(regions, position, axis,
                   (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                   ub, False)


def face_plan(face, out):
    region, cells, cols, rows_ = CR.reference(face)
    regions = [region]
    for position, axis, _ in paving.plan(rows_, cols):
        if axis == "H":
            event_row(face, "", regions, position, cells, out)
        paving._apply(regions, position, axis)


def main():
    want = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    total = []
    for face in (288, 42, 155):
        if want and face != want:
            continue
        out = []
        if face == 42:
            face42(out)
        else:
            face_plan(face, out)
        score(out, "face %d" % face)
        total.extend(out)
    score(total, "all faces")


if __name__ == "__main__":
    main()
