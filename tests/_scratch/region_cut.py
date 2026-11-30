"""Region-level recursion: split a face with openings until no piece holds one.

Shape of the recursion (read off `TessellateWithQuads`, see the hand-off spec):

    region = (outer ring, [opening rings])     rings oriented material-left
    cost   = mean(prev, cur, next) * 30 / tolerance, on *STEP edges*: an arc is
             one edge with its arc length, not eight chords.  Sampling arcs as
             chords is what made an earlier attempt cut a whole face in half.
    cut    = the cheapest edge's midpoint, perpendicular, all the way across the
             region; a cut that stopped at the first hit would only slit the
             material between two openings and split nothing.
    stop   = a region with no opening left inside it is handed over

    python tests/_scratch/region_cut.py 288
    python tests/_scratch/region_cut.py 288 --order far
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
from planar import Graph, _hit  # noqa: E402

TOL = 0.0625
SCALE = 30.0 / TOL
EPS = 1e-9


def key2(p):
    return (round(float(p[0]) / 1e-7), round(float(p[1]) / 1e-7))


def area(ring):
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))


def inside(p, ring):
    x, y = float(p[0]), float(p[1])
    hit = False
    n = len(ring)
    for i in range(n):
        x0, y0 = float(ring[i][0]), float(ring[i][1])
        x1, y1 = float(ring[(i + 1) % n][0]), float(ring[(i + 1) % n][1])
        if (y0 > y) != (y1 > y):
            at = x0 + (y - y0) * (x1 - x0) / (y1 - y0)
            if at > x:
                hit = not hit
    return hit


def probe(ring):
    n = len(ring)
    best, index = -1.0, 0
    for i in range(n):
        d = math.hypot(ring[(i + 1) % n][0] - ring[i][0], ring[(i + 1) % n][1] - ring[i][1])
        if d > best:
            best, index = d, i
    a, b = ring[index], ring[(index + 1) % n]
    d = b - a
    length = math.hypot(d[0], d[1]) or 1.0
    left = np.array([-d[1] / length, d[0] / length])
    if area(ring) < 0:
        left = -left
    return 0.5 * (a + b) + 1e-3 * left


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def corner(a, b, c):
    """Interior turn at b, in degrees, 0..360 (straight-on = 180)."""
    u = np.array([b[0] - a[0], b[1] - a[1]], dtype=float)
    v = np.array([c[0] - b[0], c[1] - b[1]], dtype=float)
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu < 1e-12 or nv < 1e-12:
        return 180.0
    cosang = max(-1.0, min(1.0, float(np.dot(u, v)) / (nu * nv)))
    ang = math.degrees(math.acos(cosang))
    # a left turn is convex material corner, a right turn is reflex
    return ang if _cross(u, v) > 0 else 360.0 - ang


def pen(angle):
    """MoI's corner penalty: right angles are free, reflex ones nearly free."""
    if abs(angle - 90.0) < 1e-6:
        return 0.0
    if abs(angle - 270.0) < 1e-6:
        return 10.0
    return angle


def _interval(m, n, ring):
    ts = []
    for i in range(len(ring)):
        a, b = ring[i], ring[(i + 1) % len(ring)]
        e = b - a
        den = _cross(n, e)
        if abs(den) < 1e-12:
            continue
        am = a - m
        t = _cross(am, e) / den
        s = _cross(am, n) / den
        if -1e-9 <= s <= 1 + 1e-9:
            ts.append(t)
    if len(ts) < 2:
        return None
    ts.sort()
    keep = []
    for i in range(len(ts) - 1):
        t0, t1 = ts[i], ts[i + 1]
        if t1 - t0 < 1e-9:
            continue
        if inside(m + 0.5 * (t0 + t1) * n, ring):
            keep.append((t0, t1))
    for t0, t1 in keep:
        if t0 <= 1e-9 and t1 >= -1e-9:
            return (t0, t1)
    return None


def _subtract(pieces, h0, h1):
    for a, b in pieces:
        if h1 <= a or h0 >= b:
            yield (a, b)
            continue
        if h0 > a:
            yield (a, h0)
        if h1 < b:
            yield (h1, b)


def load(index):
    """Loops in plane UV plus the STEP edges those loops are made of."""
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf, bounds, reverse, loops, sides = entries[index]

    elements = []                      # (uv points, true length, is a line)
    rings3d = []
    for loop in loops:
        pts3d = []
        for key, rev in loop:
            edge = edges.FindKey(key)
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edge))
            line = curve.GetType() == GeomAbs_Line
            n = 1 if line else 8
            samples = cc._edge_samples(edge, n)
            if rev:
                samples = samples[::-1]
            uv = cc._plane_uv(surf, np.asarray(samples, dtype=float))
            # a curve's parameter range is not its length; measure the samples
            length = float(np.sum(np.hypot(*(uv[1:] - uv[:-1]).T)))
            elements.append((uv, length, line))
            if len(pts3d):
                samples = samples[1:]
            pts3d.extend(samples)
        rings3d.append(np.asarray(pts3d, dtype=float))
    outer, holes, frame = cc._plane_loops(surf, rings3d)

    owner = {}
    for index_e, (uv, length, line) in enumerate(elements):
        for i in range(len(uv) - 1):
            a, b = key2(uv[i]), key2(uv[i + 1])
            owner[(a, b)] = index_e
            owner[(b, a)] = index_e
    return outer, holes, elements, owner


class Paving:
    def __init__(self, outer, holes, elements, owner, order="far"):
        self.outer = np.asarray(outer, dtype=float)
        self.holes = [np.asarray(h, dtype=float) for h in holes]
        self.elements = elements
        self.owner = owner
        self.graph = Graph()
        self.graph.add_loop(self.outer)
        for h in self.holes:
            self.graph.add_loop(h)
        self.cuts = []
        self.used = []          # (kind, coord, lo, hi) already cut along
        self.order = order

    def material(self, p):
        if not inside(p, self.outer):
            return False
        return not any(inside(p, h) for h in self.holes)

    def regions(self):
        solid, voids = [], []
        for q in self.graph.faces():
            if area(q) <= 0:
                if not self.material(probe(q)):
                    voids.append(q)
                continue
            if self.material(probe(q)):
                solid.append(q)
        out = []
        for q in solid:
            here = {key2(p) for p in q}
            mine = []
            for v in voids:
                if inside(probe(v), q) and not (here & {key2(p) for p in v}):
                    # an opening shares no vertex with the piece's outline; one
                    # that does is the bite a cut already opened, not an opening
                    mine.append(v)
            out.append((q, mine))
        return out

    def cost_rows(self, rings):
        """(p, q, length, cost, is_straight) per edge, on STEP-edge lengths."""
        rows = []
        for ring in rings:
            n = len(ring)
            chord = [math.hypot(ring[(i + 1) % n][0] - ring[i][0],
                                ring[(i + 1) % n][1] - ring[i][1]) for i in range(n)]
            span, straight = [], []
            for i in range(n):
                a, b = ring[i], ring[(i + 1) % n]
                hit = self.owner.get((key2(a), key2(b)))
                if hit is None:
                    # a cut is axis-aligned; anything else is a piece of an arc
                    axis = abs(a[0] - b[0]) < 1e-9 or abs(a[1] - b[1]) < 1e-9
                    span.append(chord[i])
                    straight.append(axis)
                else:
                    span.append(self.elements[hit][1])
                    straight.append(self.elements[hit][2])
            turn = [corner(ring[i - 1], ring[i], ring[(i + 1) % n]) for i in range(n)]
            for i in range(n):
                cost = (span[i - 1] + span[i] + span[(i + 1) % n]) / 3.0 * SCALE
                cost += pen(turn[i]) + pen(turn[(i + 1) % n])
                rows.append((ring[i], ring[(i + 1) % n], chord[i], cost, straight[i]))
        return rows

    def cheapest(self, regions):
        best = None
        for index, (outer, voids) in enumerate(regions):
            rows = self.cost_rows([outer] + voids)
            if len({(key2(a), key2(b)) for a, b, _, _, _ in rows}) < 5:
                continue                       # MoI hands over a piece this simple
            for p, q, length, cost, straight in rows:
                if length < 0.2 or not straight:
                    continue                       # openings' arcs are not cut
                d = q - p
                if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
                    continue                       # only axis-aligned edges cut
                if abs(d[1]) < 1e-6:
                    coord, lo, hi = float(q[0]), float(min(p[1], q[1])), float(max(p[1], q[1]))
                    kind = "u"
                else:
                    coord, lo, hi = float(q[1]), float(min(p[0], q[0])), float(max(p[0], q[0]))
                    kind = "v"
                for k2, c2, l2, h2 in self.used:
                    if k2 == kind and abs(c2 - coord) < 1e-6 and lo < h2 - 1e-9 and hi > l2 + 1e-9:
                        cost += 1000.0             # this edge has been cut before
                        break
                rank = (int(round(cost)), -coord if self.order == "far" else coord)
                if best is None or rank < best[0]:
                    best = (rank, p, q, length, cost, index)
        return best

    def cut_line(self, p, q, outer, voids):
        """From the edge's midpoint along the inward normal.

        The reference's cut at u=382 comes out as three pieces -- 1.5..4.0,
        36.4..52.9, 59.7..75.0 -- i.e. it stops on the first boundary it meets
        and resumes from the far side of that opening.  So the cut is the chord
        to the first hit, not a line all the way across.
        """
        length = math.hypot(q[0] - p[0], q[1] - p[1])
        if length < 1e-6:
            return None
        d = (q - p) / length
        m = 0.5 * (p + q)
        for sign in (1.0, -1.0):
            n = sign * np.array([-d[1], d[0]])
            if not self.material(m + 1e-3 * n):
                continue
            far = 1e3
            for ka, kb in self.graph.segments:
                a, b = self.graph.points[ka], self.graph.points[kb]
                hit = _hit(m, m + 1e3 * n, a, b)
                if hit is None:
                    continue
                t = (hit[0] - m[0]) * n[0] + (hit[1] - m[1]) * n[1]
                if t > 1e-7:
                    far = min(far, t)
            if far < 1e3 - 1e-6:
                return [(m, m + far * n)]
        return None

    def run(self, limit=80):
        while len(self.cuts) < limit:
            regions = [r for r in self.regions() if r[1]]
            if not regions:
                break
            pick = self.cheapest(regions)
            if pick is None:
                break
            _, p, q, length, cost, index = pick
            outer, voids = regions[index]
            pieces = self.cut_line(p, q, outer, voids)
            if not pieces:
                break
            for a, b in pieces:
                self.graph.add_segment(a, b)
            d = q - p
            if abs(d[1]) < 1e-6:
                line = ("u", round(float(0.5 * (p[0] + q[0])), 2))
            else:
                line = ("v", round(float(0.5 * (p[1] + q[1])), 2))
            self.cuts.append((line, cost, length, pieces))
            d2 = q - p
            if abs(d2[1]) < 1e-6:
                self.used.append(("u", line[1], min(p[1], q[1]), max(p[1], q[1])))
            else:
                self.used.append(("v", line[1], min(p[0], q[0]), max(p[0], q[0])))
            print("  %2d  %s=%-7.2f cost %6d  edge len %5.2f  pieces %d"
                  % (len(self.cuts), line[0], line[1], cost, length, len(pieces)))
        return self.cuts


def report(paving):
    cells = paving.regions()
    want_u = sorted(u for u, _, _ in VERTICALS)
    want_v = sorted({v for v, _, _ in HORIZONTALS})
    got_u = sorted({line[1] for line, _, _, _ in paving.cuts if line[0] == "u"})
    got_v = sorted({line[1] for line, _, _, _ in paving.cuts if line[0] == "v"})
    print("cells %d   cuts %d" % (len(cells), len(paving.cuts)))
    print("  u %s" % got_u)
    print("  v %s" % got_v)
    print("  reference u %s" % want_u)
    print("  reference v %s" % want_v)
    hit = sum(1 for v in got_u if any(abs(v - w) < 0.06 for w in want_u))
    hit += sum(1 for v in got_v if any(abs(v - w) < 0.06 for w in want_v))
    covered = sum(1 for w in want_u if any(abs(w - g) < 0.06 for g in got_u))
    covered += sum(1 for w in want_v if any(abs(w - g) < 0.06 for g in got_v))
    print("cuts matching reference: %d / %d ; reference covered %d / %d"
          % (hit, len(paving.cuts), covered, len(want_u) + len(want_v)))


def main():
    index = int(sys.argv[1]) if len(sys.argv) > 1 else 288
    order = "far"
    if "--order" in sys.argv:
        order = sys.argv[sys.argv.index("--order") + 1]
    outer, holes, elements, owner = load(index)
    print("face %d: %.1f x %.1f, %d openings, %d STEP edges"
          % (index, outer[:, 0].max() - outer[:, 0].min(),
             outer[:, 1].max() - outer[:, 1].min(), len(holes), len(elements)))
    paving = Paving(outer, holes, elements, owner, order=order)
    paving.run()
    report(paving)


if __name__ == "__main__":
    main()
