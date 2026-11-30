"""Within a ring, try the vertical cuts before the horizontal ones.

Synthetic plates only ever cut vertical lines, and face 288's hole ring 2 offers
H55.8 first only because the walk happens to meet the horizontal edge first.  If
the ring is walked so that vertical edges come first, the same array gives V222,
which is one of the cuts the reference does make.

    python tests/_scratch/first_fit4.py
    python tests/_scratch/first_fit4.py --hfirst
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


def usable(region, vfirst=True):
    skip = outer_index(region)
    for ri in [k for k in range(len(region)) if k != skip]:
        ring = region[ri]
        runs = []
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or not e.get("line") or not is_real(ring, i, j, e):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) < 1e-6:
                axis = "V"
            elif abs(d[1]) < 1e-6:
                axis = "H"
            else:
                continue
            runs.append((i, j, e, span, d, axis))
        if not runs:
            continue
        runs.sort(key=lambda r: (0 if (r[5] == "V") == vfirst else 1))
        for i, j, e, span, d, axis in runs:
            trial = ar.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return ri, i, j, e, d, axis
    return None


def run(vfirst=True, limit=60, trace=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k = live[0]
        region = regions[k]
        pick = usable(region, vfirst)
        if pick is None:
            regions.append(regions.pop(k))
            continue
        ri, i, j, e, d, axis = pick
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
    vfirst = "--hfirst" not in sys.argv
    regions, cuts = run(vfirst, trace="-v" in sys.argv)
    st = replay.score(regions, cuts)
    print("%s-first -> cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d"
          % ("V" if vfirst else "H", st["cells"], st["cuts"], st["hu"], st["hv"],
             st["both"], st["extra"]))
    print("   first eight: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts[:8]])


if __name__ == "__main__":
    main()
