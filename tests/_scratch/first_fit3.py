"""Pick the cut that leaves the thinnest strip, not the first edge in the array.

Plate G rules out length as the key (the 40-wide hole is cut before the 16-wide
one), but the strip each cut would leave sorts all four plates correctly:

    G  x30 -> min(30, 110) = 30   before  x100 -> min(100, 40) = 40
    A  x30 -> 30,  x90 -> 30      tie, takes the low one
    C  x20 -> 20   before  x105 -> 35

On face 288 the first cut is V382, whose strip is 43 mm -- the thinnest of the
u-descending list after V390.5 (34.5) is excluded.  So run the whole face on this
rule and see how far it gets.

    python tests/_scratch/first_fit3.py
    python tests/_scratch/first_fit3.py -v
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


def rows(region):
    """Every usable cut with the strip it would leave inside its own region."""
    skip = outer_index(region)
    xs = np.vstack([region[k]["pts"] for k in range(len(region)) if k != skip])
    x0, x1 = float(xs[:, 0].min()), float(xs[:, 0].max())
    y0, y1 = float(xs[:, 1].min()), float(xs[:, 1].max())
    out = []
    for ri in range(len(region)):
        if ri == skip:
            continue
        ring = region[ri]
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or not e.get("line"):
                continue
            if not is_real(ring, i, j, e):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) < 1e-6:
                pos = float(e["mid"][0])
                band = min(pos - x0, x1 - pos)
                axis = "V"
            elif abs(d[1]) < 1e-6:
                pos = float(e["mid"][1])
                band = min(pos - y0, y1 - pos)
                axis = "H"
            else:
                continue
            if band < 1e-6:
                continue
            trial = ar.split_region(region, e["mid"], d)
            if not (trial and len(trial) == 2 and all(trial)):
                continue
            out.append((round(band, 3), round(pos, 3), ri, e, d, axis, pos))
    out.sort(key=lambda r: (r[0], r[1]))
    return out


def run(limit=60, trace=False):
    regions = [ar.load(288)]
    cuts = []
    while True:
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        best = None
        for k in live:
            for row in rows(regions[k]):
                if best is None or (row[0], row[1]) < (best[0], best[1]):
                    best = (row[0], row[1], k, row)
        if best is None:
            break
        band, poskey, k, row = best
        _, _, ri, e, d, axis, pos = row
        region = regions[k]
        left, right = ar.split_region(region, e["mid"], d)
        cuts.append((axis, pos, 0.0))
        if trace:
            print("   %2d %s %8.3f  band %6.2f  ring %d  -> %d + %d"
                  % (len(cuts), axis, pos, band, ri, len(left), len(right)))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
        if len(cuts) >= limit:
            break
    return regions, cuts


def main():
    regions, cuts = run(trace="-v" in sys.argv)
    st = replay.score(regions, cuts)
    print("cells %2d  cuts %2d  u %2d/12  v %d/2  boxes %2d  extra %2d"
          % (st["cells"], st["cuts"], st["hu"], st["hv"], st["both"], st["extra"]))
    print("   cuts: %s" % [("%s%.1f" % (a, p)) for a, p, _ in cuts])


if __name__ == "__main__":
    main()
