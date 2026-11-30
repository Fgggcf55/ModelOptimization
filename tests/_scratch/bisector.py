"""The cut leaves *a vertex* along the bisector of its two edges, not the edge normal.

tessellate2.c:1473-1488 unitises two directions and adds them, then rejects the
vertex when the sum vanishes -- a straight corner has no bisector, and that is
what the 1488 flag=0 (the "cannot cut here" mark) is.  For a symmetric apex the
bisector is the symmetry axis, which is why the reference has vertical lines at
u = 56/110/222/278 while no *edge* of those openings has a vertical normal.

    python tests/_scratch/bisector.py 288
"""
import math
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402

rings = ar.load(288)
want_u = [round(u, 1) for u, _, _ in VERTICALS]
want_v = [round(v, 1) for v, _, _ in HORIZONTALS]

print("%-6s %-8s %8s %8s %7s  %s" % ("ring", "kind", "bis.u", "bis.v", "turn", "matches"))
for ri, ring in enumerate(rings):
    es = [r[2] for r in ar.runs(ring) if r[4]]
    n = len(es)
    for i in range(n):
        a, b = es[i - 1], es[i]           # the vertex between them is the start of b
        p = b["uv"][0]
        u1 = b["uv"][1] - b["uv"][0]      # leaving along b
        u2 = a["uv"][-1] - a["uv"][-2]    # arriving along a
        u1 = u1 / max(np.hypot(*u1), 1e-12)
        u2 = u2 / max(np.hypot(*u2), 1e-12)
        s = u1 + u2
        if np.hypot(*s) < 1e-6:
            print("%-6d %-8s %8.2f %8.2f %7.1f  (degenerate: straight corner)"
                  % (ri, "ban", p[0], p[1], 0.0))
            continue
        d = s / np.hypot(*s)
        if abs(d[0]) < 1e-3:
            hit = [w for w in want_u if abs(w - p[0]) < 0.6]
            print("%-6d %-8s %8.2f %8.2f %7.1f  V%s" %
                  (ri, "vert", p[0], p[1], math.degrees(math.acos(min(1, abs(np.dot(u1, u2))))),
                   hit or ""))
        elif abs(d[1]) < 1e-3:
            hit = [w for w in want_v if abs(w - p[1]) < 0.6]
            print("%-6d %-8s %8.2f %8.2f %7.1f  H%s" %
                  (ri, "horiz", p[0], p[1], math.degrees(math.acos(min(1, abs(np.dot(u1, u2))))),
                   hit or ""))
