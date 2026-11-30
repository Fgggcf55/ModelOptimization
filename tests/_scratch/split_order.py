"""How the child's edge array is ordered, and which edge it puts first.

tessellate2.c does not build the child as "all untouched rings, then all
stitched rings".  It edits the parent's array in place: the ring that the cut
crosses is replaced where it stands by the pieces the cut leaves, everything
else keeps its slot.  That difference is enough to change which edge the next
walk sees first.

First fit gave V 382.0 then H 55.8; the reference cuts V 344.5 next, which is the
vertical centre line of the rightmost hole in the *lower* row.  H 55.8 comes from
a wholly-in-one-side ring that our layout puts in slot 0 -- so try the layouts
that do not:

  whole_first    untouched rings first, stitched rings last  (today's default)
  stitched_first stitched rings first  (the ring carrying the cut leads)
  whole_rev      whole_first, every ring walked backwards
  stitched_rev   stitched_first, every ring walked backwards
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import primal_recursion as pr
import replay


def reverse_ring(ring):
    pts = np.asarray(ring["pts"], float)
    org = list(ring["org"])
    n = len(pts)
    org = [org[(n - 2 - j) % n] for j in range(n)]
    return {"pts": pts[::-1].copy(), "org": org}


def cut_lead(ring):
    """Rotate a ring so it begins on the cut, the way the OBJ's cells do.

    Every cell in the reference starts its vertex list on the edge the last cut
    left behind: cell 0 at (382, 71), cell 1 at (344.5, 67), the strip under
    H 19.2 at y = 19.2.  A cut segment is the one whose tag is None.
    """
    org = ring["org"]
    n = len(org)
    k = next((i for i in range(n) if org[i] is None), None)
    if k is None or k == 0:
        return ring
    pts = np.asarray(ring["pts"], float)
    return {"pts": np.roll(pts, -k, axis=0),
            "org": [org[(k + i) % n] for i in range(n)]}


def split_in_layout(region, m, d, layout):
    out = {1: [], -1: []}
    chains = []
    for ring in region:
        mine, whole = pr.chains_of(ring, m, d)
        for side, pts, org in whole:
            out[side].append({"pts": pts, "org": org})
        chains.extend(mine)
    stitched = {1: [], -1: []}
    for side in (1, -1):
        for pts, org in pr.stitch([c for c in chains if c[0] == side], side, m, d):
            stitched[side].append({"pts": pts, "org": org})
    if "stitched" in layout:
        out = {s: stitched[s] + out[s] for s in (1, -1)}
    else:
        out = {s: out[s] + stitched[s] for s in (1, -1)}
    if "lead" in layout:
        out = {s: [cut_lead(r) for r in out[s]] for s in (1, -1)}
    return out[1], out[-1]


def first_usable(region):
    """The first candidate in array order that really splits: (row, parts)."""
    for ri in range(1, len(region)):
        for i, j, e, span, cuttable in ar.runs(region[ri]):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = pr.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return (ri, i, j, e, span), trial
    return None, None


def run(layout, limit=30, verbose=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        rows = [(k, region) for k, region in enumerate(regions)
                if len(region) > 1 and ar.candidates(region)]
        if not rows:
            break
        k, region = rows[0]
        pick, parts = first_usable(region)
        if pick is None:
            regions.append(regions.pop(k))
            break
        ri, i, j, e, span = pick
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        regions.pop(k)
        left, right = split_in_layout(region, e["mid"], d, layout)
        cuts.append((axis, pos, 0.0))
        if verbose:
            print("   %2d %s %8.3f  ring %d run %d..%d  -> %d + %d rings"
                  % (len(cuts), axis, pos, ri, i, j, len(left), len(right)))
        if not left or not right:
            regions.append(region)
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            break
    return regions, cuts


def main():
    for layout in ("whole_first", "stitched_first", "lead", "stitched_lead"):
        regions, cuts = run(layout, verbose=True)
        st = replay.score(regions, cuts)
        print("%-14s cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d"
              % (layout, st["cells"], st["cuts"], st["hu"], st["hv"],
                 st["both"], st["extra"]))
        print("   first six: %s\n" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:6]])


if __name__ == "__main__":
    main()
