"""The whole axis-aligned candidate list, cheapest first, marked against the 16."""
import sys
import numpy as np
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import edge_rank as er
from cut_model import HORIZONTALS, VERTICALS

rings = er.ar.load(288)
want_u = sorted(u for u, _, _ in VERTICALS)
want_v = sorted({v for v, _, _ in HORIZONTALS})
rows = []
for ri, ring in enumerate(rings):
    es = [r[2] for r in er.ar.runs(ring) if r[4]]
    t = er.junction_turns(es)
    n = len(es)
    for i, e in enumerate(es):
        cost = (es[i - 1]["len"] + e["len"] + es[(i + 1) % n]["len"]) / 3.0 * er.ar.SCALE
        cost += er.pen_of(t[i - 1]) + er.pen_of(t[i])
        m, d = e["mid"], e["nrm"]
        if abs(d[0]) < 1e-6:
            axis, pos, want = "V", m[0], want_u
        elif abs(d[1]) < 1e-6:
            axis, pos, want = "H", m[1], want_v
        else:
            continue
        near = min(want, key=lambda w: abs(w - pos))
        rows.append((cost, axis, pos, near - pos, ri, e["len"], e["line"]))
rows.sort()
for k, (cost, axis, pos, off, ri, ln, line) in enumerate(rows):
    mark = "  <== reference" if abs(off) < 0.6 else ""
    if abs(off) < 0.6 or k < 24:
        print("%3d %8.0f  %s %8.3f  off %+7.3f  len %5.2f %-4s ring %2d%s"
              % (k, cost, axis, pos, off, ln, "line" if line else "arc", ri, mark))
print("\ncandidates %d, of which on a reference line %d"
      % (len(rows), sum(1 for r in rows if abs(r[3]) < 0.6)))
