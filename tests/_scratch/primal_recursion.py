"""Primal-edge recursion: split a region until it holds no opening.

Third attempt at "which cuts does MoI make".  The first two are recorded in the
spec (sections 18-20) and both are negative results:

  * a global sweep over the cost of every edge cuts far too much (103 cells);
  * the region recursion with *any* edge as a candidate never terminates
    (66 cells / 80 cuts), because every cut creates fresh short edges that are
    themselves the cheapest thing in their piece -- `u=228.98` at 0.36 mm, then
    `228.16`, `227.75`, ... halving for ever.

So the candidates are restricted to what the *STEP file* provides:

    an edge may be cut only if it lies on a straight line edge of the original
    face; a piece of a cut line, and a chord of an arc, may not.

A sub-segment of a line edge keeps its parent's identity, so this is exactly
"the cut family is the perpendiculars through the midpoints of the plate's own
edges".

Cut = the perpendicular through the edge midpoint, clipped to the material:
`u = 382` in the reference is three pieces (1.5..4.0 / 36.4..52.9 / 59.7..75.0),
i.e. one full line interrupted by the holes it runs through.

Stop = the piece holds no opening.  Then the piece is a cell, and the count
should be the reference's 18.

    python tests/_scratch/primal_recursion.py 288
    python tests/_scratch/primal_recursion.py 288 --trace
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

TOL = 0.0625
SCALE = 30.0 / TOL
SIDE_EPS = 1e-7


def area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def cross2(a, b):
    return a[0] * b[1] - a[1] * b[0]


def load(index):
    """Rings in plane UV; outer CCW, openings CW.

    `org[i]` is the STEP edge the edge `pts[i] -> pts[i+1]` came from, or None
    once a cut has created it.  Lengths are chords throughout: MoI works on the
    already discretised poly face, where an arc is a chain of chords and each
    chord is its own edge.
    """
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]

    rings = []
    fid = 0
    for loop in loops:
        pts, org = [], []
        for key, rev in loop:
            edge = edges.FindKey(key)
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            line = curve.GetType() == GeomAbs_Line
            n = 1 if line else 8
            samples = cc._edge_samples(edge, n)
            if rev:
                samples = samples[::-1]
            uv = cc._plane_uv(surf, np.asarray(samples, dtype=float))
            for k in range(len(uv) - 1):
                if not pts:
                    pts.append(uv[0])
                # one tag per *chord*: an arc is a chain of chords, and each
                # chord is an edge of its own on the discretised face
                org.append((str(key), line, tuple(uv[k]), tuple(uv[k + 1]), fid))
                pts.append(uv[k + 1])
            fid += 1
        pts = np.asarray(pts, dtype=float)
        while len(pts) > 1 and math.hypot(*(pts[-1] - pts[0])) < 1e-9:
            pts, org = pts[:-1], org[: len(pts) - 1]
        rings.append((pts, org))

    out = []
    for i, (pts, org) in enumerate(rings):
        want = area(pts) > 0 if i == 0 else area(pts) < 0
        if not want:
            pts, org = pts[::-1], org[::-1]
        out.append({"pts": pts, "org": org})
    return out


# ---------------------------------------------------------------- splitting

def refine(ring, m, d):
    """Insert line crossings so every vertex is strictly off the cut line."""
    pts, org = ring["pts"], ring["org"]
    n = len(pts)
    s = [cross2(d, p - m) for p in pts]
    new_pts, new_org = [], []
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        sa, sb = s[i], s[(i + 1) % n]
        new_pts.append(a)
        new_org.append(org[i])
        if (sa > SIDE_EPS > sb) or (sa < -SIDE_EPS < sb):
            t = sa / (sa - sb)
            new_pts.append(a + t * (b - a))
            new_org.append(org[i])
    return np.asarray(new_pts, dtype=float), new_org


def chains_of(ring, m, d):
    """(chains that touch the line, rings that lie wholly on one side).

    A chain starts *and* ends on the line: the on-line vertex is part of both
    chains it separates, otherwise the ring that the stitching builds would
    close with a diagonal instead of a segment of the cut.
    """
    pts, org = refine(ring, m, d)
    n = len(pts)
    s = [cross2(d, p - m) for p in pts]
    on = [abs(v) <= SIDE_EPS for v in s]
    if not any(on):
        return [], [(1 if s[0] > 0 else -1, pts, org)]
    if all(on):
        return [], []
    start = next(i for i in range(n) if on[i])
    order = [(start + i) % n for i in range(n)]
    chains, cur = [], None
    anchor, anchor_org = pts[start], org[start]
    for k in order[1:] + [order[0]]:
        if on[k]:
            if cur is not None:
                cur[1].append(pts[k])
                cur[2].append(org[k])
                chains.append(cur)
                cur = None
            anchor, anchor_org = pts[k], org[k]
            continue
        side = 1 if s[k] > 0 else -1
        if cur is None:
            cur = (side, [anchor, pts[k]], [anchor_org, org[k]])
        elif cur[0] == side:
            cur[1].append(pts[k])
            cur[2].append(org[k])
        else:
            raise RuntimeError("sign flip without a crossing")
    return chains, []


def stitch(chains, side, m, d):
    """Join one side's chains along the cut line into closed rings.

    Chains are ordered by their projection on the cut direction `d`, not by
    their distance from the line -- every chain end lies *on* the line, so the
    distance is zero for all of them.  The boundary of the piece on the left of
    `d` is traversed with `d` pointing along it, so its chain ends are visited in
    increasing projection; for the right-hand piece, decreasing.
    """
    if not chains:
        return []
    runs = []
    for c in chains:
        p0 = np.asarray(c[1][0], float)
        p1 = np.asarray(c[1][-1], float)
        runs.append({"pts": c[1], "org": c[2],
                     "s0": float(np.dot(d, p0 - m)), "s1": float(np.dot(d, p1 - m)),
                     "used": False})
    rings = []
    for seed in range(len(runs)):
        if runs[seed]["used"]:
            continue
        pts, org, i, closed = [], [], seed, False
        while True:
            r = runs[i]
            r["used"] = True
            if pts:
                # the segment that runs along the cut from the previous chain's
                # end to this one's start is a cut edge: it must not inherit the
                # previous chain's last tag, or it would pass for a primal edge
                org[-1] = None
            pts.extend(r["pts"])
            org.extend(r["org"])
            end = r["s1"]
            best, gap_best = None, None
            for k, c in enumerate(runs):
                gap = (c["s0"] - end) * side
                if k == seed and gap < -1e-6:
                    continue                     # the seed's start is behind us
                if gap < -1e-6:
                    continue
                if gap_best is None or gap < gap_best:
                    best, gap_best = k, gap
            if best is None or best == seed:
                closed = True
                break
            i = best
        if not closed:
            print("  !! open ring on side %d" % side)
        org[-1] = None                       # the closing segment runs along the cut
        rings.append((np.asarray(pts, dtype=float), org))
    # drop duplicated consecutive points
    out = []
    for pts, org in rings:
        keep_p, keep_o = [pts[0]], [org[0]]
        for j in range(1, len(pts)):
            if math.hypot(*(pts[j] - keep_p[-1])) > 1e-9:
                keep_p.append(pts[j])
                keep_o.append(org[j])
        if math.hypot(*(keep_p[0] - keep_p[-1])) < 1e-9 and len(keep_p) > 1:
            keep_p, keep_o = keep_p[:-1], keep_o[:-1]
        out.append((np.asarray(keep_p, dtype=float), keep_o))
    return out


def split_region(region, m, d):
    out = {1: [], -1: []}
    chains = []
    for ring in region:
        mine, whole = chains_of(ring, m, d)
        for side, pts, org in whole:
            out[side].append({"pts": pts, "org": org})
        chains.extend(mine)
    for side in (1, -1):
        for pts, org in stitch([c for c in chains if c[0] == side], side, m, d):
            out[side].append({"pts": pts, "org": org})
    return out[1], out[-1]


# ---------------------------------------------------------------- cost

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


def edge_spans(ring, arcs=False):
    """Chord length per edge, and whether the edge *is* an original edge.

    A cut through an edge splits it; neither half is the original edge any more,
    so neither may be cut again.  Without that, the two halves are always the
    shortest thing in their piece and get halved for ever (section 19.4).
    `arcs` also admits the chords of an arc: on the discretised face they are
    edges like any other, and the chord straddling a rounded end is the one whose
    midpoint is the opening's centre line.
    """
    pts = ring["pts"]
    n = len(pts)
    spans, primal = [], []
    for i in range(n):
        o = ring["org"][i]
        spans.append(float(math.hypot(*(pts[(i + 1) % n] - pts[i]))))
        whole = (o is not None and (o[1] or arcs)
                 and math.hypot(*(pts[i] - o[2])) < 1e-7
                 and math.hypot(*(pts[(i + 1) % n] - o[3])) < 1e-7)
        primal.append(bool(whole))
    return spans, primal


def pair_cuts(ring, spans, turns):
    """Axis-aligned diameters through two *vertices* of one opening.

    A rounded-rectangle opening whose corner radius is half its width has a
    single vertex at the top and at the bottom -- it has no horizontal edge at
    all, so its centre line cannot come from an edge midpoint.  MoI's second
    branch is the vertex pair (section 21.4).  Flat-sided openings fail the test
    below on purpose: their extreme vertices span a whole edge, not a point.
    """
    pts = ring["pts"]
    n = len(pts)
    out = []
    for vertical in (True, False):
        vary, same = (1, 0) if vertical else (0, 1)
        lo = int(np.argmin(pts[:, vary]))
        hi = int(np.argmax(pts[:, vary]))
        if abs(float(pts[lo][same] - pts[hi][same])) > 0.5:
            continue
        length = float(abs(pts[lo][vary] - pts[hi][vary]))
        if length < 0.2:
            continue
        m = 0.5 * (pts[lo] + pts[hi])
        d = np.array([0.0, 1.0]) if vertical else np.array([1.0, 0.0])
        cost = 0.0
        for k in (lo, hi):
            cost += ((spans[k - 1] + length + spans[(k + 1) % n]) / 3.0 * SCALE
                     + pen(turns[k]))
        out.append((0.5 * cost, m, d, length))
    return out


def candidates(region, pairs=False, order="ring", arcs=False):
    rows = []
    for ri, ring in enumerate(region):
        spans, primal = edge_spans(ring, arcs)
        n = len(spans)
        turns = [turn_at(ring["pts"][i - 1], ring["pts"][i], ring["pts"][(i + 1) % n])
                 for i in range(n)]
        for i in range(n):
            if not primal[i] or spans[i] < 0.2:
                continue
            a, b = ring["pts"][i], ring["pts"][(i + 1) % n]
            d = b - a
            if abs(d[0]) > 1e-7 and abs(d[1]) > 1e-7:
                continue
            cost = (spans[i - 1] + spans[i] + spans[(i + 1) % n]) / 3.0 * SCALE
            cost += pen(turns[i]) + pen(turns[(i + 1) % n])
            fid = ring["org"][i][4] if ring["org"][i] and len(ring["org"][i]) > 4 else 0
            e = d / spans[i]
            m = 0.5 * (a + b)
            rows.append((cost, ri, fid if order == "file" else i,
                         np.array([-e[1], e[0]]), m, spans[i], "edge"))
        if pairs and area(ring["pts"]) < 0:
            for cost, m, d, length in pair_cuts(ring, spans, turns):
                fid = 0
                for o in ring["org"]:
                    if o is not None and len(o) > 4:
                        fid = o[4]
                        break
                rows.append((cost, ri, fid if order == "file" else -1, d, m, length, "pair"))
    return rows


class Recursion:
    def __init__(self, region, trace=False, pairs=False, order="ring", arcs=False):
        self.region = region
        self.cuts = []
        self.trace = trace
        self.pairs = pairs
        self.order = order
        self.arcs = arcs
        self.cells = []

    def run(self, limit=200):
        stack = [self.region]
        while stack:
            region = stack.pop()
            rows = candidates(region, self.pairs, self.order,
                              self.arcs) if len(region) > 1 else []
            if not rows:
                self.cells.append(region)
                continue
            rows.sort(key=lambda r: (round(r[0], 6), r[1], r[2]))
            cost, ri, tie, d, m, length, kind = rows[0]
            left, right = split_region(region, m, d)
            self.cuts.append((m, d, length, cost, kind))
            if self.trace:
                print("  %2d %-4s (%7.2f,%6.2f) len %6.2f cost %6d  %d rings -> %d+%d"
                      % (len(self.cuts), kind, m[0], m[1], length, cost, len(region),
                         len(left), len(right)))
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
    us = sorted({round(float(m[0]), 2) for m, d, _, _, _ in cuts if abs(d[0]) < 1e-6})
    vs = sorted({round(float(m[1]), 2) for m, d, _, _, _ in cuts if abs(d[1]) < 1e-6})
    want_u = sorted(u for u, _, _ in VERTICALS)
    want_v = sorted({v for v, _, _ in HORIZONTALS})
    print("  u    %s" % us)
    print("  ref  %s" % want_u)
    print("  v    %s" % vs)
    print("  ref  %s" % want_v)
    hit = sum(1 for u in us if any(abs(u - w) < 0.06 for w in want_u))
    miss = [round(w, 1) for w in want_u if not any(abs(w - u) < 0.06 for u in us)]
    hitv = sum(1 for v in vs if any(abs(v - w) < 0.06 for w in want_v))
    missv = [round(w, 1) for w in want_v if not any(abs(w - v) < 0.06 for v in vs)]
    print("  u hit %d/%d missed %s ; v hit %d/%d missed %s"
          % (hit, len(want_u), miss, hitv, len(want_v), missv))
    for c in cells:
        r = c[0]["pts"]
        print("   cell %5.1f..%5.1f x %5.1f..%5.1f  (%d pts, %d rings)"
              % (r[:, 0].min(), r[:, 0].max(), r[:, 1].min(), r[:, 1].max(), len(r), len(c)))


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    trace = "--trace" in sys.argv
    region = load(index)
    print("face %d: %d rings, %d edges" % (index, len(region),
                                           sum(len(r["pts"]) for r in region)))
    rec = Recursion(region, trace=trace, pairs="--pairs" in sys.argv, arcs="--arcs" in sys.argv,
                    order="file" if "--order" in sys.argv and
                    sys.argv[sys.argv.index("--order") + 1] == "file" else "ring")
    cells = rec.run()
    report(cells, rec.cuts)


if __name__ == "__main__":
    main()
