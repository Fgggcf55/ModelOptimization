"""The isolated one-column plates, read back as the lines MoI actually drew.

k_ladder.json lists line coordinates but not where each line ends, so it cannot
say whether a vertical stops.  The meshed .obj files can: a cell's boundary *is*
the cut set, so a cell edge at u with its v extent is the line and how far it
went.  Welding those edges across the cells recovers the drawing.

This matters because the k_pick_* plates hold one column pair and nothing else.
Whatever they show is the local rule with no neighbours to blame, so comparing
them with k_24 tells us whether a vertical stops for a local reason or because
of what else is on the plate.

    ./runtime/python.exe tests/_scratch/pick.py
    ./runtime/python.exe tests/_scratch/pick.py k_pick_3_21 k_24
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, str(Path(__file__).resolve().parent))

from wire_diff import read, weld  # noqa: E402

ORACLE = Path("D:/moi_capture/_oracle")


def plane_polys(path, axis=1, tol=0.05):
    """The planar cells as (n, 2) arrays in the two axes that are not ``axis``."""
    verts, faces = read(str(path))
    verts, faces = weld(verts, faces)
    keep = []
    for f in faces:
        p = verts[f]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        ln = np.linalg.norm(n)
        if ln <= 1e-12 or abs(n[axis] / ln) < 0.98:
            continue
        keep.append(f)
    if not keep:
        return []
    level = float(np.median([verts[f][:, axis].mean() for f in keep]))
    a, b = [i for i in range(3) if i != axis]
    out = []
    for f in keep:
        p = verts[f]
        if abs(float(p[:, axis].mean()) - level) > tol:
            continue
        out.append(np.stack([p[:, a], p[:, b]], axis=1))
    return out


def edges(polys, tol=0.05):
    """The drawn lines.

    A cut is shared by the two cells it separates, so its edge appears twice --
    once from each side.  A hole edge and a plate edge appear once, because the
    other side is not a cell.  Counting occurrences is therefore the whole
    filter, and it needs to know nothing about where the holes are.
    """
    seen = {}
    for pts in polys:
        n = len(pts)
        for i in range(n):
            (x0, y0), (x1, y1) = pts[i], pts[(i + 1) % n]
            a = (round(float(x0), 3), round(float(y0), 3))
            b = (round(float(x1), 3), round(float(y1), 3))
            key = (a, b) if a <= b else (b, a)
            seen[key] = seen.get(key, 0) + 1
    vert, horiz = set(), set()
    for (a, b), n in seen.items():
        if n < 2:
            continue
        if abs(a[0] - b[0]) < tol and abs(a[1] - b[1]) > tol:
            vert.add((round(a[0], 1), round(min(a[1], b[1]), 1), round(max(a[1], b[1]), 1)))
        elif abs(a[1] - b[1]) < tol and abs(a[0] - b[0]) > tol:
            horiz.add((round(a[1], 1), round(min(a[0], b[0]), 1), round(max(a[0], b[0]), 1)))
    return sorted(vert), sorted(horiz)


def merge(lines, tol=0.6):
    """Join collinear edges that touch: one drawn line, several cell sides."""
    out = []
    for c, a, b in sorted(lines):
        if out and abs(out[-1][0] - c) < 0.05 and a <= out[-1][2] + tol:
            out[-1] = (out[-1][0], out[-1][1], max(out[-1][2], b))
        else:
            out.append((c, a, b))
    return out


def by_line(vert):
    """One entry per drawn vertical: its u and the span it covers.

    A cut that passes through a hole is broken into pieces by the hole, so the
    pieces have to be joined again -- the gaps between them are holes, not
    missing line.  Joining them is what recovers the line's real end points.
    """
    out = {}
    for u, a, b in vert:
        if u not in out:
            out[u] = [a, b]
        else:
            out[u][0] = min(out[u][0], a)
            out[u][1] = max(out[u][1], b)
    return sorted((u, v[0], v[1]) for u, v in out.items())


def report(tag, polys):
    if not polys:
        print("  %-14s no planar cells" % tag)
        return
    vert, horiz = edges(polys)
    vs = by_line(vert)
    hs = merge(horiz)
    lo = min(p[:, 1].min() for p in polys)
    hi = max(p[:, 1].max() for p in polys)
    short = [u for u, a, b in vs if not (a - lo < 0.6 and hi - b < 0.6)]
    print("  %-14s %2d cells, v %6.1f..%6.1f, %2d verticals, %d short"
          % (tag, len(polys), lo, hi, len(vs), len(short)))
    for u, a, b in vs:
        print("      V u %7.1f   v %6.1f..%6.1f   %s"
              % (u, a, b, "full" if u not in short else "SHORT"))
    for v, a, b in hs:
        print("      H v %7.1f   u %6.1f..%6.1f" % (v, a, b))
    if not vs:
        print("      no verticals")


def scan(names):
    """One line per plate: enough to use the ladder as a labelled set."""
    print("  %-8s %5s %4s %4s  %s" % ("plate", "cells", "V", "short", "short u"))
    for n in names:
        p = ORACLE / (n + ".obj")
        if not p.exists():
            continue
        polys = plane_polys(p)
        if not polys:
            continue
        vert, _horiz = edges(polys)
        vs = by_line(vert)
        lo = min(q[:, 1].min() for q in polys)
        hi = max(q[:, 1].max() for q in polys)
        short = [u for u, a, b in vs if not (a - lo < 0.6 and hi - b < 0.6)]
        print("  %-8s %5d %4d %4d  %s"
              % (n, len(polys), len(vs), len(short),
                 " ".join("%.0f" % (u + 246.4) for u in short) or "-"))


def main():
    if "--ladder" in sys.argv:
        scan(["k_%02d" % i for i in range(1, 25)])
        return
    names = sys.argv[1:] or ["k_pick_3_21", "k_pick_2_20", "k_pick_6_17",
                             "k_pick_5_23", "k_24"]
    for n in names:
        p = ORACLE / (n + ".obj")
        if not p.exists():
            print("  %-14s missing" % n)
            continue
        report(n, plane_polys(p))


if __name__ == "__main__":
    main()
