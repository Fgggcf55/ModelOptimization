"""Score the candidates with MoI's own walk cost instead of "first that fits".

Section 41.10: the local rules top out at 13/13 on two-hole faces and 5/9 on the
24-hole plate, and the slot an opening sits in moves cuts 170 mm away, so what is
missing is the *order the walk meets the openings* -- not another statistic over
the candidate array.  ``app/forgebridge/paving.py`` holds that walk's pieces and
was never wired.

This file wires them.  The decompile (tessellate2.c:1099-1235) scores one
candidate edge at a time:

    cost = int((d1 + d2 + d3) / 3 * 30 / tol) + int(pen(a2)) + int(pen(a1))

    a1  = IsConvexCorner(candidate)          -- the corner the walk leaves by
    a2  = IsConvexCorner(candidate->0x30)    -- the corner it enters by
    d1..d3 = the tessellation callback at the endpoints of the candidate and
             its two neighbours (0x30, 0x38); on a plane this is the deviation
             from the surface, so it is 0 and the whole distance term vanishes
    pen(90) = 0, pen(270) = 10, anything else is its own value in degrees
    ties   = ``if (best <= cost) continue`` -> the earlier edge in the array wins

The three points of the callback are the candidate edge's own point (0x70/78/80)
and the endpoint points of its two neighbour edges.  In the cutter's terms the
candidate edge runs from the split vertex m across the material to the far wall:
a2 is the corner at m (the offering edge turns onto the cut, always 90 because
the cut leaves along the edge normal), a1 is the corner at the far wall.  So the
only thing that can separate two cuts on a flat face is **the angle at which the
cut lands on the wall** -- 0 if perpendicular, 10 if it doubles back, else the
raw angle.

Everything else -- which runs are legal, the hole invalidation of section 32.2,
the split itself -- is first_fit6's, so the two can be compared cut for cut.

    python tests/_scratch/walk_sim.py
    python tests/_scratch/walk_sim.py -v          # print every cut and its cost
    python tests/_scratch/walk_sim.py --dump      # only the first region's table
    python tests/_scratch/walk_sim.py --reuse     # add the 1000-per-use term
    python tests/_scratch/walk_sim.py --no-dead   # section 32.2 switched off
"""
import sys
import time

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import first_fit6 as ff6
import replay
from forgebridge import paving

LIMIT = 20          # section 35.4: more cuts than this is not a convergence
TOL = 0.0625        # cad_cells.TOL, the tolerance the export divides by
USES = {}           # edge signature -> how many cuts already used it

# the sixteen lines the reference cuts on face 288 (section 36.2)
REF = [("V", p) for p in (56, 110, 124.5, 144.5, 164.5, 194.5, 222, 234.5,
                          278, 304.5, 344.5, 382)] + \
      [("H", p) for p in (15.7, 20.7, 41.6, 55.8)]

# first_fit6 keeps these inside run(); the bury() call is the same function, so
# they live here for walk_sim's own loop.
ff6.dead_rings, ff6.dead_edges = set(), set()


def crossings(region, m, d):
    """Where the infinite line through ``m`` along ``d`` meets every ring."""
    m = np.asarray(m, float)
    d = np.asarray(d, float)
    out = []
    for ri, ring in enumerate(region):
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
                out.append((float(t), ri, k, float(min(max(s, 0.0), 1.0))))
    out.sort()
    return out


def landing(region, m, d):
    """The far end of the cut, and the corner the walk turns there.

    The cut starts at m -- the midpoint of the edge that offered it, which
    ``MakeVertexSplitPolyEdge`` turns into a vertex -- and runs along the edge
    normal into the material.  The first boundary it meets is where it stops:
    the outside wall, or the near side of another opening, which is why a cut
    through a hole comes out as two segments (section 21.1).
    """
    hits = crossings(region, m, d)
    far = [(t, ri, k, s) for t, ri, k, s in hits if t > 1e-7]
    if not far:
        return None
    t, ri, k, s = far[0]
    q = np.asarray(m, float) + t * np.asarray(d, float)
    pts = region[ri]["pts"]
    n = len(pts)
    a, b = pts[k], pts[(k + 1) % n]
    seg = b - a
    ln = float(np.hypot(*seg))
    if ln < 1e-12:
        return None
    # the walk carries on along the wall with the material on its left, so the
    # outgoing direction is the ring's own direction at the crossing.  A landing
    # exactly on a vertex has two: the one it arrives at is behind it, so step
    # to the next segment rather than reading the corner backwards.
    if s > 1.0 - 1e-9:
        nxt = pts[(k + 2) % n] - b
        if float(np.hypot(*nxt)) > 1e-12:
            q, seg, ln = b, nxt, float(np.hypot(*nxt))
    corner = ar.turn_at(np.asarray(m, float), q, q + seg / ln)
    return dict(q=q, corner=float(corner), ring=ri, seg=k, s=s, dist=float(t))


def candidate_cost(region, ring_i, e, d):
    """MoI's cost for the cut this edge offers, plus the numbers behind it."""
    land = landing(region, e["mid"], d)
    if land is None:
        return None
    # a2: the corner at m, where the offering edge turns onto the cut
    a2 = 90.0
    a1 = land["corner"]
    cost = paving.score(a1, a2, 0.0, TOL)
    if USES:
        cost += 1000 * USES.get(ff6.edge_sig(e), 0)
    return dict(cost=cost, a1=a1, a2=a2, land=land, ring=ring_i, edge=e, d=d)


def all_candidates(region, lines_only=False, no_h=False):
    """Every legal cut the region offers, in the array order the walk sees."""
    skip = ff6.outer_index(region)
    out = []
    for ri in [k for k in range(len(region)) if k != skip]:
        ring = region[ri]
        if ff6.DEAD and ff6.ring_sig(ring) in ff6.dead_rings:
            continue
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable:
                continue
            if lines_only and not e.get("line"):
                continue
            if ff6.DEAD and ff6.edge_sig(e) in ff6.dead_edges:
                continue
            if not ff6.is_real(ring, i, j, e):
                continue
            if abs(span - e["len"]) > 1e-6 * max(1.0, e["len"]):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
                continue
            if no_h and abs(d[1]) < 1e-6:
                continue
            trial = ar.split_region(region, e["mid"], d)
            if not trial or len(trial) != 2 or not all(trial):
                continue
            item = candidate_cost(region, ri, e, d)
            if item is not None:
                out.append(item)
    return out


def pick(region, lines_only=False, no_h=False, dump=False):
    """Lowest cost in array order; ties stay with the earlier edge."""
    cand = all_candidates(region, lines_only, no_h)
    if not cand:
        return None
    costs = [c["cost"] for c in cand]
    best = min(costs)
    ties = sum(1 for c in costs if abs(c - best) < 1e-9)
    if dump:
        print("    %-6s %-8s %-7s %-7s %-8s %s"
              % ("ring", "cut", "a1", "a2", "cost", "lands on"))
        for c in sorted(cand, key=lambda c: c["cost"]):
            e = c["edge"]
            axis = "V" if abs(c["d"][0]) < 1e-6 else "H"
            pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
            print("    %-6d %-8s %-7.2f %-7.2f %-8.2f ring %d seg %d  t=%.2f  %s"
                  % (c["ring"], "%s%.1f" % (axis, pos), c["a1"], c["a2"], c["cost"],
                     c["land"]["ring"], c["land"]["seg"], c["land"]["dist"],
                     "arc" if not e.get("line") else "line"))
        print("    candidates %d, best %.2f, ties at best %d" % (len(cand), best, ties))
        seen = {}
        for c in cand:
            seen[round(c["cost"], 2)] = seen.get(round(c["cost"], 2), 0) + 1
        print("    distinct costs: %s"
              % ", ".join("%.2f x%d" % (k, v) for k, v in sorted(seen.items())))
    first = next(c for c in cand if abs(c["cost"] - best) < 1e-9)
    return first, len(cand), ties


def bury_line(region, m, d, dead_edges):
    """Retire only the line the cut used, not every edge of the ring it crossed.

    Section 32.2 measured that a cut through an opening stops that opening's
    centre line from ever cutting again -- the *line*, which is why two holes
    sharing one cut both go quiet.  first_fit6 took the harder reading and buried
    every edge of every crossed ring, which leaves fragments with candidates that
    nothing is allowed to take (the stall this file prints).  Here an edge dies
    only if it lies on the cut line it was offered by, or on the same line on the
    other side of the opening.
    """
    m = np.asarray(m, float)
    d = np.asarray(d, float)
    killed = []
    for ring in region:
        for e in ring["org"]:
            if e is None:
                continue
            sig = ff6.edge_sig(e)
            if sig is None or sig in dead_edges:
                continue
            w = np.asarray(e["mid"], float) - m
            along = abs(float(w[0] * d[1] - w[1] * d[0]))     # distance to the line
            nrm = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(along) < 1e-6 and abs(abs(float(nrm @ d)) - 1.0) < 1e-6:
                dead_edges.add(sig)
                killed.append(sig)
    return killed


def run(lines_only=False, limit=LIMIT, trace=False, no_h=False, face=None,
        cover=None, bury="ring", gate="old", slot="append"):
    if face is None:
        regions = [ar.load(288)]
    else:
        loaded = ar.load(0, path=face, pick="most_loops")
        if ff6.wideniff(loaded):
            loaded = ff6.rot90(loaded)
        regions = [loaded]
    cuts = []
    stall = 0
    stats = []
    while len(cuts) < limit:
        # first_fit6 gates on ar.candidates(), which is the old cost model's list;
        # this file picks from its own, so "open" lets any fragment that still
        # has more than one ring be asked (pick() returns None if it has none)
        if gate == "open":
            live = [k for k, r in enumerate(regions) if len(r) > 1]
        else:
            live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        got = pick(region, lines_only, no_h, dump=(trace and len(cuts) == 0))
        if got is None:
            regions.append(regions.pop(k))
            stall += 1
            if stall > 4 * len(regions) + 8:
                print("   !! every region with candidates refuses to cut -- stalled")
                break
            continue
        stall = 0
        item, ncand, ties = got
        e, d = item["edge"], item["d"]
        axis = "V" if abs(d[0]) < 1e-6 else "H"
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        if cover is not None:
            for c in all_candidates(region, lines_only, no_h):
                cc = c["edge"]
                ax = "V" if abs(c["d"][0]) < 1e-6 else "H"
                cp = float(cc["mid"][0]) if ax == "V" else float(cc["mid"][1])
                for ra, rp in REF:
                    if ra == ax and abs(cp - rp) < 0.6:
                        cover.setdefault((ra, rp), set()).add(len(cuts))
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, 0.0))
        stats.append((axis, pos, item["cost"], item["a1"], ncand, ties))
        if bury == "line":
            killed = bury_line(region, e["mid"], d, ff6.dead_edges)
        elif bury == "none":
            killed = []
        else:
            killed = ff6.bury(region, e["mid"], d, ff6.dead_rings, ff6.dead_edges)
        key = ff6.edge_sig(e)
        if key is not None:
            USES[key] = USES.get(key, 0) + 1
        if trace:
            print("   %2d %s %8.3f  ring %d  cost %7.2f  a1 %6.2f  %d cand / %d tie"
                  "  -> %d + %d   pierces %d"
                  % (len(cuts), axis, pos, item["ring"], item["cost"], item["a1"],
                     ncand, ties, len(left), len(right), len(killed)))
        if not left or not right:
            print("   !! degenerate split at %s %.3f" % (axis, pos))
            break
        if slot == "inplace":
            # tessellate2.c edits the parent's edge array where it stands: the
            # ring the cut crosses is replaced by the pieces, everything else
            # keeps its slot.  So the fragment just made is at the index the
            # parent had, and the next walk starts there, not at the end.
            regions[k] = right
            regions.append(left)
        else:
            regions.pop(k)
            regions.extend([left, right])
    return regions, cuts, stats


def main():
    if "--no-dead" in sys.argv:
        ff6.DEAD = False
    lines_only = "--lines" in sys.argv
    no_h = "--no-h" in sys.argv
    face = None
    if "--face" in sys.argv:
        face = sys.argv[sys.argv.index("--face") + 1]
    t0 = time.time()
    if "--dump" in sys.argv:
        region = ar.load(288) if face is None else ar.load(0, path=face, pick="most_loops")
        pick(region, lines_only, no_h, dump=True)
        return
    ff6.dead_rings, ff6.dead_edges = set(), set()
    cover = {} if "--cover" in sys.argv else None
    bury = "ring"
    gate = "old"
    slot = "append"
    for a in sys.argv:
        if a.startswith("--bury="):
            bury = a.split("=", 1)[1]
        if a.startswith("--gate="):
            gate = a.split("=", 1)[1]
        if a.startswith("--slot="):
            slot = a.split("=", 1)[1]
    regions, cuts, stats = run(lines_only, trace="-v" in sys.argv, no_h=no_h,
                               face=face, cover=cover, bury=bury, gate=gate,
                               slot=slot)
    st = replay.score(regions, cuts)
    print("walk%s%s%s%s -> cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d   %.0fs"
          % (" lines" if lines_only else "",
             " no-h" if no_h else "",
             "" if ff6.DEAD else " no-dead",
             "" if bury == "ring" and gate == "old" and slot == "append"
             else " %s/%s/%s" % (bury, gate, slot),
             st["cells"], st["cuts"], st["hu"], st["hv"], st["both"], st["extra"],
             time.time() - t0))
    print("   first ten: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:10]])
    if stats:
        blind = sum(1 for s in stats if s[5] > 1)
        print("   cost ties at the best value on %d of %d cuts; candidates per cut %d..%d"
              % (blind, len(stats), min(s[4] for s in stats), max(s[4] for s in stats)))
    if cover is not None:
        hit = [k for k in REF if k in cover]
        print("   reference lines ever offered as a candidate: %d/%d" % (len(hit), len(REF)))
        for ra, rp in REF:
            at = sorted(cover.get((ra, rp), ()))
            print("      %s%-6.1f %s" % (ra, rp, "steps %s" % at if at else "-- never offered"))


if __name__ == "__main__":
    main()
