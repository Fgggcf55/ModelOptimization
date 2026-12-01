"""Analytic-edge recursion: the cut starts at an edge's *midpoint*, arc or line.

`primal_recursion.py` (chord edges) got 15 of the reference's 18 cells but put
the cuts in the wrong places, and the reason is visible in one row of the
reference: `u = 110` is the centre line of the stadium-shaped opening at
`u = 110`, and that opening has **no horizontal edge** -- its bottom is a
semicircle.  The only point of that opening that can produce a vertical cut is
the midpoint of the semicircle, where the normal is vertical.

So the edges are the analytic ones, as section 18.2 of the spec says: a line is
one edge, an arc is one edge with its arc length, and the cut leaves the edge
at its parameter midpoint along the edge's normal.  Nothing about our own
sampling enters the decision -- sampling only decides where the polyline is cut.

    python tests/_scratch/arc_recursion.py 288
    python tests/_scratch/arc_recursion.py 288 --trace
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
from OCP.BRepAdaptor import BRepAdaptor_Curve  # noqa: E402
from OCP.GeomAbs import GeomAbs_Line  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402

from cut_model import HORIZONTALS, VERTICALS  # noqa: E402
from forgebridge import cad_cells as cc  # noqa: E402
from primal_recursion import area, cross2, split_region  # noqa: E402

TOL = 0.0625
# A closed edge's own length is the distance between its ends, and those are the
# same point -- so a whole circle scores 0 and becomes the first cut, which is
# what the reference does at u=56.  Set CLOSED_COST=1 to score it on its length
# instead and watch u=56 never get cut at all (section 24.2).
CLOSED_COST = float(__import__("os").environ.get("CLOSED_COST", "0.0"))
# How much the cut's own length counts.  The synthetic probes (section 26) show
# that a lone hole is not cut by its own edge lengths at all: a 20x20, a 24x20,
# a 20x26 and a 16x26 hole in the same 120x60 plate all cut the same way, and the
# direction only flips when the plate's width passes its height.  So the length
# of the cut line belongs in the score; this weight asks how much.
CUT_WEIGHT = float(__import__("os").environ.get("CUT_WEIGHT", "0.0"))
# Which three lengths the score averages: the ring neighbours of the edge
# ("ring", the reading from section 21), or the two pieces the cut leaves plus
# the edge itself ("rim", the reading the single-hole probes support).
COST_MODE = __import__("os").environ.get("COST_MODE", "ring")
# The decompiler rejects a cut whose measured distance is not above 20.0
# (`if (20.0 < local_res8)`, tessellate2.c around 4440).  That is the only thing
# in the binary that would stop a face from being sliced into slivers.
MIN_CUT = float(__import__("os").environ.get("MIN_CUT", "0.0"))
SCALE = 30.0 / TOL


def polyline(uv):
    return np.asarray(uv, dtype=float)


def along(uv, fraction):
    """Point and direction at a fraction of the polyline's length."""
    seg = np.hypot(*(uv[1:] - uv[:-1]).T)
    total = float(seg.sum())
    want = fraction * total
    run = 0.0
    for i, s in enumerate(seg):
        if run + s >= want or i == len(seg) - 1:
            t = 0.0 if s < 1e-12 else (want - run) / s
            return uv[i] + t * (uv[i + 1] - uv[i]), (uv[i + 1] - uv[i]) / max(s, 1e-12)
        run += s
    return uv[-1], (uv[-1] - uv[-2]) / max(np.hypot(*(uv[-1] - uv[-2])), 1e-12)


P04 = "D:/moi_capture/p04.stp"


def load(index, path=P04, pick=None):
    """Rings as [{'uv', 'len', 'mid', 'nrm', 'line'}], outer CCW, openings CW.

    `index` is a face index in the part; `pick="most_loops"` instead takes the
    face that carries the most holes, which is how the synthetic plates are
    read (their index depends on how the boolean happened to build them).
    """
    reader = STEPControl_Reader()
    reader.ReadFile(path)
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    if pick == "most_loops":
        index = max(range(len(entries)), key=lambda i: len(entries[i][3]))
    surf, bounds, reverse, loops, sides = entries[index]

    rings = []
    for loop in loops:
        ring = []
        for key, rev in loop:
            edge = edges.FindKey(key)
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            line = curve.GetType() == GeomAbs_Line
            samples = cc._edge_samples(edge, 1 if line else 16)
            if rev:
                samples = samples[::-1]
            uv = polyline(cc._plane_uv(surf, np.asarray(samples, dtype=float)))
            length = float(np.sum(np.hypot(*(uv[1:] - uv[:-1]).T)))
            mid, tangent = along(uv, 0.5)
            # The *true* parameter midpoint and its tangent.  The polyline's own
            # half-length point lands on a sample, and the chord there is up to
            # half a sampling step off the tangent -- 4.3 degrees on a 6.7 radius
            # arc, which is enough to miss a vertical cut.  MoI reads the curve
            # (ComputeBinormal), so the cut is the real normal.
            f, l = curve.FirstParameter(), curve.LastParameter()
            if l > f:
                m = 0.5 * (f + l)
                h = 1e-5 * (l - f)
                a = curve.Value(m)
                b = curve.Value(min(m + h, l))
                if b.Distance(a) < 1e-12:
                    b = curve.Value(max(m - h, f))
                two = cc._plane_uv(surf, np.array([[a.X(), a.Y(), a.Z()],
                                                   [b.X(), b.Y(), b.Z()]]))
                t = two[1] - two[0]
                if np.hypot(*t) > 1e-12:
                    mid = two[0]
                    tangent = t / np.hypot(*t)
                    # a finite difference leaves ~1e-5 of the other component;
                    # snap it, or an axis-aligned cut reads as a diagonal one
                    if abs(tangent[0]) < 1e-4:
                        tangent = np.array([0.0, 1.0 if tangent[1] > 0 else -1.0])
                    elif abs(tangent[1]) < 1e-4:
                        tangent = np.array([1.0 if tangent[0] > 0 else -1.0, 0.0])
            ring.append({"uv": uv, "len": length, "mid": np.asarray(mid, float),
                         "nrm": np.array([-tangent[1], tangent[0]]), "line": line,
                         "curve": curve, "plane": lambda pts: cc._plane_uv(surf, pts)})
        rings.append(ring)

    out = []
    for i, ring in enumerate(rings):
        pts, org = [], []
        for e in ring:
            uv = e["uv"]
            for k in range(len(uv) - 1):
                if not pts:
                    pts.append(uv[k])
                org.append(e)                 # tag the segment that starts here
                pts.append(uv[k + 1])
        if len(pts) > 1 and math.hypot(*(pts[-1] - pts[0])) < 1e-9:
            pts, org = pts[:-1], org[: len(pts) - 1]
        ring_area = area(np.asarray(pts, float))
        if (i == 0) == (ring_area < 0):
            # new segment j is the old segment (n-2-j) walked backwards
            n = len(org)
            pts = pts[::-1]
            org = [org[(n - 2 - j) % n] for j in range(n)]
        out.append({"pts": np.asarray(pts, float), "org": org})
    return out


def runs(ring):
    """Maximal runs of segments that came from one analytic edge.

    A cut segment has no parent: it is a run of its own, cuttable = False, and
    it still counts as the neighbour when its two sides are scored.
    """
    org = ring["org"]
    pts = ring["pts"]
    n = len(org)
    out = []
    i = 0
    while i < n:
        e = org[i]
        j = i
        span = 0.0
        while j < n and org[j] is e:
            span += float(np.hypot(*(pts[(j + 1) % n] - pts[j])))
            j += 1
        out.append((i, j - 1, e if e is not None else {"len": span, "line": False}, span,
                    e is not None))
        i = j
    return out


def _inside(region, p):
    total = 0
    for ring in region:
        pts = ring["pts"]
        n = len(pts)
        hit = 0
        for k in range(n):
            a, b = pts[k], pts[(k + 1) % n]
            if (a[1] > p[1]) != (b[1] > p[1]):
                t = (p[1] - a[1]) / (b[1] - a[1])
                if p[0] < a[0] + t * (b[0] - a[0]):
                    hit += 1
        total += hit & 1
    return total % 2 == 1


def chord_of(region, m, d):
    """Length of the cut across the fragment, ignoring the holes in the way.

    The material length (`span_of`) rewards a line for threading holes, because
    each hole eats a piece of it.  The probes say the opposite: in a tall plate
    with two stacked holes MoI cuts twice horizontally rather than once
    vertically through both, and a vertical cut spans the long side either way.
    So the length that matters is the chord between the outer wall and back.
    """
    outer = max(region, key=lambda r: abs(area(r["pts"])))
    pts = outer["pts"]
    n = len(pts)
    m = np.asarray(m, dtype=float)
    d = np.asarray(d, dtype=float)
    lo = hi = None
    for k in range(n):
        a = pts[k]
        b = pts[(k + 1) % n]
        e = b - a
        den = d[0] * e[1] - d[1] * e[0]
        if abs(den) < 1e-12:
            continue
        w = a - m
        t = (w[0] * e[1] - w[1] * e[0]) / den
        s = (w[0] * d[1] - w[1] * d[0]) / den
        if s < -1e-9 or s > 1.0 + 1e-9:
            continue
        if t > 1e-9:
            hi = t if hi is None else max(hi, t)
        elif t < -1e-9:
            lo = t if lo is None else min(lo, t)
    if lo is None or hi is None:
        return 0.0
    return hi - lo


def span_of(region, m, d):
    """How much material the cut removes: the length of the line inside it.

    A line through a hole leaves two separate segments, so the pieces between
    crossings are tested one by one and only the ones inside the material count.
    """
    m = np.asarray(m, dtype=float)
    d = np.asarray(d, dtype=float)
    ts = []
    for ring in region:
        pts = ring["pts"]
        n = len(pts)
        for k in range(n):
            a = pts[k]
            b = pts[(k + 1) % n]
            e = b - a
            den = d[0] * e[1] - d[1] * e[0]
            if abs(den) < 1e-12:
                continue
            w = a - m
            t = (w[0] * e[1] - w[1] * e[0]) / den
            s = (w[0] * d[1] - w[1] * d[0]) / den
            if -1e-9 <= s <= 1.0 + 1e-9:
                ts.append(t)
    ts.sort()
    total = 0.0
    odd = False
    for i in range(len(ts) - 1):
        gap = ts[i + 1] - ts[i]
        if gap < 1e-9:
            continue          # a crossing that lands on a vertex toggles twice
        odd = not odd
        if odd:
            total += gap
    return total


def pen(turn):
    if abs(turn - 90.0) < 1e-6:
        return 0.0
    if abs(turn - 270.0) < 1e-6:
        return 10.0
    return turn


def turn_at(a, b, c):
    u, v = b - a, c - b
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu < 1e-12 or nv < 1e-12:
        return 0.0
    cosang = max(-1.0, min(1.0, float(np.dot(u, v)) / (nu * nv)))
    ang = math.degrees(math.acos(cosang))
    if ang < 1e-6:
        return 0.0
    return ang if cross2(u, v) > 0 else 360.0 - ang


def closed_axes(e):
    """A closed edge is split at parameter 0.5 first, then each half has a midpoint.

    A full circle has no midpoint of its own -- its parameter midpoint is the
    point opposite the seam, and the normal there is horizontal, which the
    reference does not cut.  `MakeVertexSplitPolyEdge` (tessellate2.c:4755) splits
    such an edge at 0.5, and the halves' midpoints are the top and the bottom of
    the circle: two vertical cuts on one line, u=56 in the reference.
    """
    curve = e.get("curve")
    if curve is None:
        return []
    uv = e["uv"]
    if math.hypot(*(uv[0] - uv[-1])) > 1e-6:
        return []
    f, l = curve.FirstParameter(), curve.LastParameter()
    if not l > f:
        return []
    out = []
    for frac in (0.25, 0.75):
        m = f + frac * (l - f)
        h = 1e-5 * (l - f)
        a = curve.Value(m)
        b = curve.Value(m + h)
        two = e["plane"](np.array([[a.X(), a.Y(), a.Z()], [b.X(), b.Y(), b.Z()]]))
        t = two[1] - two[0]
        norm = float(np.hypot(*t))
        if norm < 1e-12:
            continue
        t = t / norm
        nrm = np.array([-t[1], t[0]])
        if abs(nrm[0]) > 1e-3 and abs(nrm[1]) > 1e-3:
            continue
        # the finite difference leaves ~3e-5 of the other component; snap it, or
        # the cut reads as a diagonal one
        if abs(nrm[0]) < 1e-3:
            nrm = np.array([0.0, 1.0 if nrm[1] > 0 else -1.0])
        else:
            nrm = np.array([1.0 if nrm[0] > 0 else -1.0, 0.0])
        out.append((np.asarray(two[0], dtype=float), nrm, 0.5 * e["len"]))
    return out


_COST_CACHE = {}
CACHE_COST = __import__("os").environ.get("CACHE_COST", "") == "1"
# tessellate2.c:1188 sums three `(int)` terms, so lengths that differ by a
# fraction of a millimetre land on the same score -- and the tie is then broken
# by the order the edges sit in the face's array, not by the geometry.
INT_COST = __import__("os").environ.get("INT_COST", "") == "1"


def candidates(region, verbose=False):
    rows = []
    for ri, ring in enumerate(region):
        rs = runs(ring)
        if not rs:
            continue
        n = len(ring["pts"])
        for k, (i, j, e, span, cuttable) in enumerate(rs):
            if not cuttable:
                continue
            if abs(span - e["len"]) > 1e-6 * max(1.0, e["len"]):
                continue                     # a piece of an edge is not the edge
            if e["len"] < 0.2:
                continue
            prev = rs[k - 1]
            nxt = rs[(k + 1) % len(rs)]
            if COST_MODE == "rim" or MIN_CUT or CUT_WEIGHT:
                reach = span_of(region, e["mid"], e["nrm"])
                if MIN_CUT and reach < MIN_CUT:
                    continue
            if COST_MODE == "ext":
                cost = (e["len"] + chord_of(region, e["mid"], e["nrm"])) / 3.0 * SCALE
            elif COST_MODE == "rim":
                # the three sides of the cell the cut would create: the edge
                # itself, and the two pieces the cut leaves either side
                cost = (e["len"] + reach) / 3.0 * SCALE
            else:
                cost = (prev[2]["len"] + e["len"] + nxt[2]["len"]) / 3.0 * SCALE
            part = cost
            pa = pen(turn_at(ring["pts"][(i - 1) % n], ring["pts"][i],
                             ring["pts"][(i + 1) % n]))
            pb = pen(turn_at(ring["pts"][(j - 1) % n], ring["pts"][j],
                             ring["pts"][(j + 1) % n]))
            cost += pa + pb
            if INT_COST:
                # tessellate2.c:1188 truncates all three terms to int before
                # summing, which turns near-equal lengths into exact ties
                cost = float(int(part) + int(pa) + int(pb))

            if CACHE_COST:
                # tessellate2.c:1134 recomputes a score only when it is zero, so
                # an edge keeps the number it was first given, however its
                # neighbours change afterwards
                key = id(e)
                if key in _COST_CACHE:
                    cost = _COST_CACHE[key]
                else:
                    _COST_CACHE[key] = cost
            if CUT_WEIGHT:
                cost += CUT_WEIGHT * reach
            rows.append((cost, ri, i, j, e, span))
            # a closed edge is cut from the midpoint of each half, after the
            # split; the halves are as long as the edge's own length would
            # suggest, and the cost is scored on that half
            for mid, nrm, half in closed_axes(e):
                # see CLOSED_COST: 0 is the reading the reference supports
                rows.append((CLOSED_COST * half * SCALE, ri, i, j,
                             {"mid": mid, "nrm": nrm, "len": half, "line": False},
                             span))
    return rows


class Recursion:
    def __init__(self, region, trace=False):
        self.region = region
        self.cuts = []
        self.cells = []
        self.trace = trace

    def run(self, limit=200):
        stack = [self.region]
        while stack:
            region = stack.pop()
            rows = candidates(region) if len(region) > 1 else []
            if not rows:
                self.cells.append(region)
                continue
            rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
            cost, ri, i, j, e, span = rows[0]
            m = e["mid"]
            d = e["nrm"] / max(np.hypot(*e["nrm"]), 1e-12)
            left, right = split_region(region, m, d)
            self.cuts.append((m, d, e["mid"], e["len"], cost, e["line"]))
            if self.trace:
                print("  %2d from (%7.2f,%6.2f) %s len %6.2f cost %6d  %d rings -> %d+%d"
                      % (len(self.cuts), m[0], m[1], "line" if e["line"] else "arc ",
                         e["len"], cost, len(region), len(left), len(right)))
            if not left or not right:
                print("  !! degenerate split")
                self.cells.append(region)
                continue
            stack.append(left)
            stack.append(right)
            if len(self.cuts) >= limit:
                print("  !! limit")
                break
        return self.cells


def report(cells, cuts):
    print("cells %d   cuts %d   (reference 18 cells / 16 cuts)" % (len(cells), len(cuts)))
    us = sorted({round(float(m[0]), 2) for m, d, _, _, _, _ in cuts if abs(d[0]) < 1e-6})
    vs = sorted({round(float(m[1]), 2) for m, d, _, _, _, _ in cuts if abs(d[1]) < 1e-6})
    want_u = sorted(u for u, _, _ in VERTICALS)
    want_v = sorted({v for v, _, _ in HORIZONTALS})
    print("  u    %s" % us)
    print("  ref  %s" % want_u)
    print("  v    %s" % vs)
    print("  ref  %s" % want_v)
    hit = sum(1 for u in us if any(abs(u - w) < 0.06 for w in want_u))
    miss = [round(w, 1) for w in want_u if not any(abs(w - u) < 0.06 for u in us)]
    hitv = sum(1 for v in vs if any(abs(v - w) < 0.06 for w in want_v))
    missv = [round(w, 1) for w in want_v if not any(abs(v - w) < 0.06 for v in vs)]
    print("  u hit %d/%d missed %s ; v hit %d/%d missed %s"
          % (hit, len(want_u), miss, hitv, len(want_v), missv))
    for c in cells:
        r = max(c, key=lambda q: abs(area(q["pts"])))["pts"]
        print("   cell %7.1f..%7.1f x %6.1f..%6.1f  (%d pts, %d rings)"
              % (r[:, 0].min(), r[:, 0].max(), r[:, 1].min(), r[:, 1].max(), len(r), len(c)))


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    region = load(index)
    print("face %d: %d rings, %d edges" % (index, len(region),
                                           sum(len(r["org"]) for r in region)))
    rec = Recursion(region, trace="--trace" in sys.argv)
    report(rec.run(), rec.cuts)


if __name__ == "__main__":
    main()
