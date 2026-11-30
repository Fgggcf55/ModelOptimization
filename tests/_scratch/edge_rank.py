"""Every analytic edge of the face, scored with the formula read off the binary.

    cost = trunc((len(prev) + len(this) + len(next)) / 3 * 30/tol)
           + pen(turn at the start) + pen(turn at the end)   (90 -> 0, 270 -> 10)

No axis filter and no "original edge only" filter: the decompiled loop walks the
face's whole edge array (tessellate2.c:1099-1235).  The cut it produces leaves
the edge at its midpoint along the edge's normal, so the line is printed too.

    python tests/_scratch/edge_rank.py 288 [n]
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402


def turn(u, v):
    """Signed turn from direction u to direction v, in degrees (CCW positive)."""
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu < 1e-12 or nv < 1e-12:
        return 0.0
    cosang = max(-1.0, min(1.0, float(np.dot(u, v)) / (nu * nv)))
    ang = math.degrees(math.acos(cosang))
    return ang if (u[0] * v[1] - u[1] * v[0]) > 0 else 360.0 - ang


def junction_turns(ring):
    n = len(ring)
    out = []
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        out.append(turn(a["uv"][-1] - a["uv"][-2], b["uv"][1] - b["uv"][0]))
    return out


INTERIOR = "--interior" in sys.argv


def pen_of(t):
    """MoI adds the corner angle raw, with 90 -> 0 and 270 -> 10.

    Our `turn` is the signed turn, so a tangent junction reads 0 or 360, and a
    right angle reads 90 or 270 depending on the winding.  `--interior` reads it
    as the interior angle instead: (180 - turn) % 360, which makes 90 and 270
    the two right-angle cases and a tangent junction 180.
    """
    if INTERIOR:
        return ar.pen((180.0 - t) % 360.0)
    return ar.pen(t)


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    top = int(sys.argv[2]) if len(sys.argv) > 2 else 14
    rings = ar.load(index)
    # the loader returns {pts, org}; the analytic edges are the runs of org
    edges = []
    for ring in rings:
        rs = [r for r in ar.runs(ring) if r[4]]
        edges.append([r[2] for r in rs])
    want_u = [u for u, _, _ in VERTICALS]
    want_v = [v for v, _, _ in HORIZONTALS]
    rows = []
    for ri, ring in enumerate(edges):
        n = len(ring)
        t = junction_turns(ring)
        for i, e in enumerate(ring):
            cost = (ring[i - 1]["len"] + e["len"] + ring[(i + 1) % n]["len"]) / 3.0 * ar.SCALE
            cost += pen_of(t[i - 1]) + pen_of(t[i])
            m, d = e["mid"], e["nrm"]
            if abs(d[0]) < 1e-6:
                kind = "V u=%7.2f" % m[0]
                near = min(want_u, key=lambda w: abs(w - m[0])) if want_u else None
                gap = abs(near - m[0]) if near is not None else 999
            elif abs(d[1]) < 1e-6:
                kind = "H v=%7.2f" % m[1]
                near = min(want_v, key=lambda w: abs(w - m[1])) if want_v else None
                gap = abs(near - m[1]) if near is not None else 999
            else:
                ang = math.degrees(math.atan2(d[1], d[0])) % 90.0
                kind = "tilt %6.2f deg  (%6.2f,%6.2f)" % (ang, m[0], m[1])
                gap = 999
            rows.append((cost, ri, i, e["line"], e["len"], kind, gap,
                         pen_of(t[i - 1]), pen_of(t[i])))
    rows.sort(key=lambda r: (r[0], r[1], r[2]))
    print("%-9s %6s %-4s %-6s %8s %6s %6s %5s" %
          ("cost", "len", "line", "ring", "kind", "pen1", "pen2", "hit"))
    for cost, ri, i, line, ln, kind, gap, p1, p2 in rows[:top]:
        print("%9.0f %6.2f %-4s %-6d %-28s %6.0f %6.0f %5s" %
              (cost, ln, "line" if line else "arc", ri, kind, p1, p2,
               "yes" if gap < 0.6 else ""))
    ax = [r for r in rows if r[6] < 0.6]
    print("\naxis-aligned candidates within 0.6 mm of a reference line: %d" % len(ax))
    for cost, ri, i, line, ln, kind, gap, p1, p2 in sorted(ax)[:10]:
        print("  %8.0f %s len %.2f ring %d" % (cost, kind, ln, ri))


if __name__ == "__main__":
    main()
