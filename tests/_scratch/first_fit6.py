"""Hole invalidation: once a cut passes through a ring, none of its edges cut again.

Section 32.2 measured this on plate B: two holes sharing one cut, and after that
cut neither hole's horizontal centre line is ever used, even though both edges
are still in the material.  first_fit5 had no such rule, so with arcs-first the
semicircles keep offering cuts on the fragments they have been cut into and the
recursion never terminates (section 35.3: seven minutes, killed).

This file implements the rule and then re-runs arcs-first on top of it:

    * `crossed_rings()` asks `chains_of` -- the very function `split_region`
      uses -- which rings of a region the cut line splits;
    * every edge of such a ring is entered in a dead set, keyed by **geometry**
      (midpoint, length, line/arc) rather than by object id, and `usable()`
      refuses any run whose edge is dead;
    * the ring's own signature (bbox centre, area, vertex count) is kept too, so
      a fragment that reproduces a dead hole wholesale is refused as well.

    python tests/_scratch/first_fit6.py
    python tests/_scratch/first_fit6.py --arcs-first
    python tests/_scratch/first_fit6.py --lines --arcs-first   # old edge filter
    python tests/_scratch/first_fit6.py --no-dead --arcs-first # rule switched off
"""
import sys
import time

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import primal_recursion as pr
import replay

LIMIT = 20          # section 35.4: more cuts than this is not a convergence
DEAD = True
STATS = {"ring_dead": 0, "edge_dead": 0, "arc_seen": 0}


def is_real(ring, i, j, e):
    uv = e.get("uv")
    if uv is None:
        return True
    a, b = uv[0], uv[-1]
    pts = ring["pts"]
    p0, p1 = pts[i], pts[(j + 1) % len(pts)]
    return ((np.hypot(*(p0 - a)) < 1e-7 and np.hypot(*(p1 - b)) < 1e-7)
            or (np.hypot(*(p0 - b)) < 1e-7 and np.hypot(*(p1 - a)) < 1e-7))


def outer_index(region):
    return max(range(len(region)),
               key=lambda k: abs(float(ar.area(region[k]["pts"]))))


def ring_sig(ring):
    """Geometry of a ring, coarse enough to survive a re-cut renumbering."""
    p = ring["pts"]
    cx = 0.5 * (float(p[:, 0].min()) + float(p[:, 0].max()))
    cy = 0.5 * (float(p[:, 1].min()) + float(p[:, 1].max()))
    return (round(cx, 2), round(cy, 2), round(abs(float(ar.area(p))), 2), len(p))


def edge_sig(e):
    """One analytic edge's identity, by geometry: where, how long, line or arc."""
    if e.get("uv") is None:
        return None
    m = e["mid"]
    return (round(float(m[0]), 2), round(float(m[1]), 2),
            round(float(e["len"]), 2), bool(e.get("line")))


def crossed_rings(region, m, d):
    """Rings the cut line actually splits -- same test split_region makes."""
    out = []
    for ri, ring in enumerate(region):
        chains, _ = pr.chains_of(ring, m, d)
        if chains:
            out.append(ri)
    return out


def bury(region, m, d, dead_rings, dead_edges):
    """Enter every edge of every crossed ring in the dead set.

    The outer ring is crossed by every cut by definition, so it is not a hole
    and is left alone -- burying it would only hide the plate's own boundary.
    """
    killed = []
    outer = outer_index(region)
    for ri in crossed_rings(region, m, d):
        if ri == outer:
            continue
        ring = region[ri]
        dead_rings.add(ring_sig(ring))
        seen = set()
        for e in ring["org"]:
            if e is None or id(e) in seen:
                continue
            seen.add(id(e))
            s = edge_sig(e)
            if s is not None:
                dead_edges.add(s)
        killed.append((ri, ring_sig(ring)))
    return killed


def cut_axis(e):
    if e.get("nrm") is None:
        return None
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V"
    if abs(d[1]) < 1e-6:
        return "H"
    return None


def usable(region, dead_rings, dead_edges, lines_only=False, arcs_first=False,
           need_arcs=False, no_h=False):
    skip = outer_index(region)
    for ri in [k for k in range(len(region)) if k != skip]:
        ring = region[ri]
        if DEAD and ring_sig(ring) in dead_rings:
            STATS["ring_dead"] += 1
            continue                     # this is a dead hole, revived by the cut
        runs = list(ar.runs(ring))
        if need_arcs:
            # one ring's edges, but an arc goes first only where this ring has no
            # straight edge able to give the same cut direction -- ring 2 can only
            # cut vertically through its two semicircles, so V222 is offered before
            # H55.8 without demoting every other ring's straight sides
            have = {cut_axis(e) for i, j, e, s, c in runs
                    if c and e.get("line") and cut_axis(e)}
            runs.sort(key=lambda r: 0 if (not r[2].get("line")
                                          and cut_axis(r[2]) not in have) else 1)
        elif arcs_first:
            runs.sort(key=lambda r: 0 if not r[2].get("line") else 1)
        for i, j, e, span, cuttable in runs:
            if not cuttable:
                continue
            if lines_only and not e.get("line"):
                continue
            if DEAD and edge_sig(e) in dead_edges:
                STATS["edge_dead"] += 1
                continue                 # section 32.2: a cut hole never cuts
            if not is_real(ring, i, j, e):
                continue
            # a piece of an edge is not the edge
            if abs(span - e["len"]) > 1e-6 * max(1.0, e["len"]):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
                continue
            if no_h and abs(d[1]) < 1e-6:
                continue                 # section 39: MoI never cuts a hole's H line
            trial = ar.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return ri, i, j, e, d
    return None


def rot90(rings):
    """Put the plate's long side back on u.

    A face rebuilt by `BRepBuilderAPI_MakeFace(outer)` does not keep face 288's
    own plane frame: the k-ladder faces come out with the 425 side along v, so
    "vertical" and "horizontal" swap and `--no-h` filters the wrong axis.  A
    rigid +90 degree turn (determinant +1, ring orientation preserved) puts it
    back.  Only used for the k-faces; face 288 itself is already upright.
    """
    out = []
    for ring in rings:
        new = dict(ring)
        p = ring["pts"]
        new["pts"] = np.column_stack([-p[:, 1], p[:, 0]])
        org = []
        for e in ring["org"]:
            if e is None:
                org.append(None)
                continue
            f = dict(e)
            for key in ("uv", "mid", "nrm"):
                if f.get(key) is not None:
                    a = np.asarray(f[key], float)
                    f[key] = np.column_stack([-a[:, 1], a[:, 0]]) if a.ndim == 2 \
                        else np.array([-a[1], a[0]])
            org.append(f)
        new["org"] = org
        out.append(new)
    return out


def wideniff(rings):
    """True when the loaded plate's long side is on v, not u."""
    p = max(rings, key=lambda r: abs(float(ar.area(r["pts"]))))["pts"]
    return (p[:, 1].max() - p[:, 1].min()) > (p[:, 0].max() - p[:, 0].min())


def run(lines_only=False, limit=LIMIT, trace=False, arcs_first=False,
        need_arcs=False, no_h=False, face=None):
    if face is None:
        regions = [ar.load(288)]
    else:
        loaded = ar.load(0, path=face, pick="most_loops")
        if wideniff(loaded):
            loaded = rot90(loaded)
        regions = [loaded]
    cuts = []
    dead_rings, dead_edges = set(), set()
    stall = 0
    while len(cuts) < limit:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        pick = usable(region, dead_rings, dead_edges, lines_only, arcs_first,
                      need_arcs, no_h)
        if pick is None:
            regions.append(regions.pop(k))
            stall += 1
            if stall > 4 * len(regions) + 8:
                print("   !! every region with candidates refuses to cut -- stalled")
                break
            continue
        stall = 0
        ri, i, j, e, d = pick
        axis = "V" if abs(d[0]) < 1e-6 else "H"
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, 0.0))
        killed = bury(region, e["mid"], d, dead_rings, dead_edges)
        if trace:
            print("   %2d %s %8.3f  ring %d run %d..%d  %-4s -> %d + %d   pierces %d"
                  % (len(cuts), axis, pos, ri, i, j,
                     "line" if e.get("line") else "arc", len(left), len(right),
                     len(killed)))
        regions.pop(k)
        if not left or not right:
            print("   !! degenerate split at %s %.3f" % (axis, pos))
            break
        regions.extend([left, right])
    return regions, cuts


def main():
    global DEAD
    lines_only = "--lines" in sys.argv
    arcs_first = "--arcs-first" in sys.argv
    need_arcs = "--need-arcs" in sys.argv
    no_h = "--no-h" in sys.argv
    if "--no-dead" in sys.argv:
        DEAD = False
    t0 = time.time()
    face = None
    if "--face" in sys.argv:
        face = sys.argv[sys.argv.index("--face") + 1]
    regions, cuts = run(lines_only, trace="-v" in sys.argv, arcs_first=arcs_first,
                        need_arcs=need_arcs, no_h=no_h, face=face)
    st = replay.score(regions, cuts)
    print("%s%s%s -> cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d   %.0fs"
          % ("lines only" if lines_only else "lines+arcs",
             " arcs-first" if arcs_first else (" need-arcs" if need_arcs else "")
             + (" no-h" if no_h else ""),
             "" if DEAD else " no-dead",
             st["cells"], st["cuts"], st["hu"], st["hv"], st["both"], st["extra"],
             time.time() - t0))
    print("   first ten: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:10]])
    print("   rule fired: ring-signature skips %d, dead-edge skips %d"
          % (STATS["ring_dead"], STATS["edge_dead"]))


if __name__ == "__main__":
    main()
