"""Where can a cut start, and which opening does it bisect?

Every cut the reference makes is an **axis line of one opening**: the line
through the opening's symmetry axis, in u or in v.  That is a much stronger
statement than "a line through an edge midpoint", because it says which opening
paid for the cut -- and the answer decides everything, since a cut that passes
through an opening destroys it, and with it the competing axis of that opening.

So this tool lists, for one face:

  * every axis-aligned cut an analytic edge can start (edge -> line),
  * which of those lines the reference actually uses,
  * which openings each line would bisect,
  * and the conflicts: pairs of lines that bisect each other's opening, where
    the reference had to pick one.

    python tests/_scratch/axis_lines.py 288
    python tests/_scratch/axis_lines.py 288 --conflicts
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402


def closed_edge_axes_of(ring):
    """The closed edges of one ring, as candidate lines (see closed_edge_axes)."""
    out = []
    for (i, j, e, span, ok) in ar.runs(ring):
        if ok:
            out.extend(closed_edge_axes(e))
    return out


def boxes(rings):
    out = []
    for r in rings:
        p = r["pts"]
        out.append((float(p[:, 0].min()), float(p[:, 0].max()),
                    float(p[:, 1].min()), float(p[:, 1].max())))
    return out


def closed_edge_axes(e):
    """A closed edge is split at parameter 0.5, and the halves keep its normals.

    A full circle has no midpoint of its own: its parameter midpoint is the
    point opposite the seam, and the normal there is horizontal -- that gives
    v = 37.5, which the reference does not have.  MoI splits such an edge at 0.5
    (`MakeVertexSplitPolyEdge`, tessellate2.c:4755), and then each half has its
    own midpoint: at a quarter and at three quarters of the original range, i.e.
    the top and the bottom of the circle.  Both normals are vertical, and both
    give the same line -- u = 56, which the reference does have.
    """
    curve = e.get("curve")
    uv = e["uv"]
    if curve is None or math.hypot(*(uv[0] - uv[-1])) > 1e-6:
        return []
    f, l = curve.FirstParameter(), curve.LastParameter()
    out = []
    for frac in (0.25, 0.75):
        m = f + frac * (l - f)
        h = 1e-5 * (l - f)
        a = curve.Value(m)
        b = curve.Value(m + h)
        two = e["plane"](np.array([[a.X(), a.Y(), a.Z()], [b.X(), b.Y(), b.Z()]]))
        t = two[1] - two[0]
        n = math.hypot(*t)
        if n < 1e-12:
            continue
        t = t / n
        nrm = np.array([-t[1], t[0]])
        if abs(nrm[0]) > 1e-3 and abs(nrm[1]) > 1e-3:
            continue
        out.append(("V" if abs(nrm[1]) > 0.5 else "H",
                    float(two[0][0] if abs(nrm[1]) > 0.5 else two[0][1]), e))
    return out


def axis_cuts(rings):
    """(kind, position, ring, edge) for every axis-aligned edge normal."""
    rows = []
    for ri, ring in enumerate(rings):
        for (i, j, e, span, ok) in ar.runs(ring):
            if not ok:
                continue
            d = e["nrm"]
            n = math.hypot(*d)
            if n < 1e-9:
                continue
            if abs(d[0] / n) > 1e-6 and abs(d[1] / n) > 1e-6:
                continue                       # a diagonal cut, not axis-aligned
            # the cut runs along the normal: a vertical normal cuts vertically
            vertical = abs(d[1] / n) > 1e-6
            pos = float(e["mid"][0] if vertical else e["mid"][1])
            rows.append((("V" if vertical else "H"), pos, ri, e, span))
        for kind, pos, e in closed_edge_axes_of(ring):
            rows.append((kind, pos, ri, e, 2.0 * math.pi * 30.0 / 2.0))
    return rows


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    rings = ar.load(index)
    cut = axis_cuts(rings)
    box = boxes(rings)
    want_v = [u for u, _, _ in VERTICALS]
    want_h = {v for v, _, _ in HORIZONTALS}

    def used(kind, pos):
        if kind == "V":
            return any(abs(pos - w) < 0.05 for w in want_v)
        return any(abs(pos - w) < 0.05 for w in want_h)

    # group identical lines: one line can be started from several edges
    groups = {}
    for kind, pos, ri, e, span in cut:
        key = (kind, round(pos, 3))
        groups.setdefault(key, []).append((ri, e, span))

    order = sorted(groups, key=lambda k: (k[0] != "V", k[1]))
    print("%-3s %9s %-4s %3s %-5s %8s  %s"
          % ("ax", "line", "ref", "n", "type", "len", "rings / edge lengths"))
    for kind, pos in order:
        src = groups[(kind, pos)]
        src_sorted = sorted(src, key=lambda r: -r[1]["len"])
        ri, e, span = src_sorted[0]
        lens = " ".join("%.2f" % s[2] for s in src_sorted[:4])
        print("%-3s %9.3f %-4s %3d %-5s %8.3f  rings %s / %s"
              % (kind, pos, "yes" if used(kind, pos) else "-", len(src),
                 "line" if e["line"] else "arc", e["len"],
                 ",".join(str(s[0]) for s in src_sorted[:4]), lens))

    # every opening has to be bisected by one of the reference's lines
    print("\nopenings bisected by the reference's lines:")
    print("%3s %-24s %s" % ("#", "box", "bisecting lines"))
    bad = 0
    for ri in range(1, len(rings)):
        u0, u1, v0, v1 = box[ri]
        vs = [u for u in want_v if u0 < u < u1]
        hs = [v for v in want_h if v0 < v < v1]
        if not vs and not hs:
            bad += 1
        print("%3d u %7.2f..%7.2f v %6.2f..%6.2f  %s%s"
              % (ri, u0, u1, v0, v1,
                 " ".join("u=%.1f" % u for u in vs),
                 (" " if vs else "") + " ".join("v=%.1f" % v for v in hs)))
    print("openings with no reference line through them: %d" % bad)

    if "--conflicts" not in sys.argv:
        return
    # A line that runs through an opening removes that opening, and with it the
    # competing axis of that opening.  Which one wins is the open question.
    print("\nconflicting pairs (each line crosses the other's opening):")
    lines = [("V", u) for u in want_v] + [("H", v) for v in want_h]
    seen = set()
    for a in range(len(lines)):
        for b in range(a + 1, len(lines)):
            ka, pa = lines[a]
            kb, pb = lines[b]
            if ka == kb:
                continue
            u_line, v_line = (pa, pb) if ka == "V" else (pb, pa)
            hits = [ri for ri in range(1, len(rings))
                    if box[ri][0] < u_line < box[ri][1]
                    and box[ri][2] < v_line < box[ri][3]]
            if len(hits) == 1:
                ri = hits[0]
                key = (ka, round(pa, 1), kb, round(pb, 1))
                if key in seen:
                    continue
                seen.add(key)
                print("  u=%-7.1f v=%-6.1f cross opening %2d (u %.2f..%.2f v %.2f..%.2f)"
                      % (u_line, v_line, ri, box[ri][0], box[ri][1],
                         box[ri][2], box[ri][3]))


if __name__ == "__main__":
    main()
