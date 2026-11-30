"""Let arcs give cuts too.

ring 2's left and right sides are not lines -- they are semicircles of 16 chords,
line=False.  Their midpoint normal is horizontal, so the cut they offer is V222,
which is one of the positions the reference cuts at.  first_fit dropped every
non-line edge, so those rings offered only the horizontal centre line H55.8 and
the second cut could never be the right one.

    python tests/_scratch/first_fit5.py
    python tests/_scratch/first_fit5.py --lines    # the old behaviour
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import replay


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


def usable(region, lines_only=False, arcs_first=False):
    skip = outer_index(region)
    for ri in [k for k in range(len(region)) if k != skip]:
        ring = region[ri]
        runs = list(ar.runs(ring))
        if arcs_first:
            runs.sort(key=lambda r: 0 if not r[2].get("line") else 1)
        for i, j, e, span, cuttable in runs:
            if not cuttable:
                continue
            if lines_only and not e.get("line"):
                continue
            if not is_real(ring, i, j, e):
                continue
            # a piece of an edge is not the edge
            if abs(span - e["len"]) > 1e-6 * max(1.0, e["len"]):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) > 1e-6 and abs(d[1]) > 1e-6:
                continue
            trial = ar.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return ri, i, j, e, d
    return None


def run(lines_only=False, limit=60, trace=False, arcs_first=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        pick = usable(region, lines_only, arcs_first)
        if pick is None:
            regions.append(regions.pop(k))
            continue
        ri, i, j, e, d = pick
        axis = "V" if abs(d[0]) < 1e-6 else "H"
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, 0.0))
        if trace:
            print("   %2d %s %8.3f  ring %d run %d..%d  %s  -> %d + %d"
                  % (len(cuts), axis, pos, ri, i, j,
                     "line" if e.get("line") else "arc", len(left), len(right)))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            break
    return regions, cuts


def main():
    lines_only = "--lines" in sys.argv
    arcs_first = "--arcs-first" in sys.argv
    regions, cuts = run(lines_only, trace="-v" in sys.argv, arcs_first=arcs_first)
    st = replay.score(regions, cuts)
    print("%s%s -> cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d"
          % ("lines only" if lines_only else "lines+arcs",
             " arcs-first" if arcs_first else "", st["cells"], st["cuts"],
             st["hu"], st["hv"], st["both"], st["extra"]))
    print("   first ten: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:10]])


if __name__ == "__main__":
    main()
