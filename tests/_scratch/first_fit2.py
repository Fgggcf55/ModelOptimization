"""The two fixes that made plate G match, run on face 288.

On plate G the model cut a fake edge (x70) that stitch had created inside the
piece, and then cut the outer ring's centre line because first_fit skipped ring 0
to "skip the outer ring" -- but after a split the outer ring is not ring 0 any
more.  Fixing both turned 4 cells into 3, and the cut order into MoI's own.

Both fixes rely on nothing face-specific:
  primal   a run must still start and end on the analytic edge's own endpoints
  outer    skip the largest ring, not ring 0

    python tests/_scratch/first_fit2.py
    python tests/_scratch/first_fit2.py --no-primal
    python tests/_scratch/first_fit2.py --ring0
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


def usable(region, primal=True, ring0=False):
    skip = {} if ring0 else {outer_index(region)}
    for ri in [k for k in range(len(region)) if k not in skip]:
        for i, j, e, span, cuttable in ar.runs(region[ri]):
            if not cuttable or not e.get("line"):
                continue
            if primal and not is_real(region[ri], i, j, e):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = ar.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return ri, i, j, e, span
    return None


def run(primal=True, ring0=False, limit=60, trace=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        pick = usable(region, primal, ring0)
        if pick is None:
            regions.append(regions.pop(k))
            continue
        ri, i, j, e, span = pick
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, 0.0))
        if trace:
            print("   %2d %s %8.3f  ring %d run %d..%d  -> %d + %d"
                  % (len(cuts), axis, pos, ri, i, j, len(left), len(right)))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            break
    return regions, cuts


def main():
    flags = sys.argv[1:]
    primal = "--no-primal" not in flags
    ring0 = "--ring0" in flags
    regions, cuts = run(primal, ring0, trace="-v" in flags)
    st = replay.score(regions, cuts)
    print("primal %s  skip %s -> cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d"
          % ("on" if primal else "off", "ring0" if ring0 else "largest",
             st["cells"], st["cuts"], st["hu"], st["hv"], st["both"], st["extra"]))
    print("   first six: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:6]])


if __name__ == "__main__":
    main()
