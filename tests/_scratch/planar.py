"""Planar arrangement on a face's own loops, used to test paving models.

A face with openings is turned into a graph: every loop is a closed polyline,
every paving cut is an extra segment.  Segments are split at both ends wherever
they meet, so T-junctions and crossings become graph nodes and the faces of the
graph are the cells.  Points stay in plane UV; nothing is projected twice.

This is a scratch tool.  It exists so a paving model can be stated as "these
segments" and judged against the reference in a second instead of a whole
conversion run.
"""
import math

import numpy as np

TOL = 1e-7


def _key(p):
    return (round(float(p[0]) / TOL), round(float(p[1]) / TOL))


def _hit(a, b, c, d):
    """Intersection point of segments ab and cd, or None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    if not (-1e-9 <= t <= 1 + 1e-9 and -1e-9 <= u <= 1 + 1e-9):
        return None
    p = (a[0] + t * r[0], a[1] + t * r[1])
    return p


class Graph:
    def __init__(self):
        self.points = {}      # key -> (x, y)
        self.links = {}       # key -> set of neighbour keys
        self.segments = []    # (key_a, key_b), always split at every meeting

    def node(self, p):
        k = _key(p)
        if k not in self.points:
            self.points[k] = (float(p[0]), float(p[1]))
            self.links[k] = set()
        return k

    def _link(self, ka, kb):
        if ka == kb:
            return
        self.links[ka].add(kb)
        self.links[kb].add(ka)
        self.segments.append((ka, kb))

    def add_segment(self, a, b):
        a = (float(a[0]), float(a[1]))
        b = (float(b[0]), float(b[1]))
        if math.hypot(b[0] - a[0], b[1] - a[1]) < TOL:
            return
        # Where the new segment meets the existing ones.
        mine = [a, b]
        stale = {}
        for index, (ka, kb) in enumerate(self.segments):
            pa, pb = self.points[ka], self.points[kb]
            hit = _hit(a, b, pa, pb)
            if hit is None:
                continue
            mine.append(hit)
            stale.setdefault(index, []).append(hit)
        mine.sort(key=lambda p: (p[0] - a[0]) ** 2 + (p[1] - a[1]) ** 2)
        for i in range(len(mine) - 1):
            self._link(self.node(mine[i]), self.node(mine[i + 1]))
        # ... and the existing segments have to be split there as well.
        for index in sorted(stale, reverse=True):
            ka, kb = self.segments[index]
            del self.segments[index]
            pa, pb = self.points[ka], self.points[kb]
            cuts = [pa, pb] + stale[index]
            cuts.sort(key=lambda p: (p[0] - pa[0]) ** 2 + (p[1] - pa[1]) ** 2)
            keys = [ka] + [self.node(p) for p in cuts[1:-1]] + [kb]
            if len(keys) > 2:
                # The original link would cut straight across the new node.
                self.links[ka].discard(kb)
                self.links[kb].discard(ka)
            for i in range(len(keys) - 1):
                if keys[i] != keys[i + 1]:
                    self.links[keys[i]].add(keys[i + 1])
                    self.links[keys[i + 1]].add(keys[i])
                    self.segments.append((keys[i], keys[i + 1]))

    def add_loop(self, ring):
        keys = [self.node(p) for p in ring]
        for i in range(len(keys)):
            self.add_segment(self.points[keys[i]], self.points[keys[(i + 1) % len(keys)]])

    def faces(self):
        """Every face as a ring of points."""
        order = {}
        for k, near in self.links.items():
            p = self.points[k]
            order[k] = sorted(near, key=lambda n: math.atan2(self.points[n][1] - p[1],
                                                             self.points[n][0] - p[0]))
        seen = set()
        out = []
        for k, near in order.items():
            for n in near:
                if (k, n) in seen:
                    continue
                ring = []
                a, b = k, n
                while (a, b) not in seen:
                    seen.add((a, b))
                    ring.append(self.points[a])
                    around = order[b]
                    index = around.index(a)
                    a, b = b, around[(index - 1) % len(around)]
                if len(ring) >= 3:
                    out.append(np.asarray(ring, dtype=float))
        return out

    def area(self, ring):
        x, y = ring[:, 0], ring[:, 1]
        return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y))
