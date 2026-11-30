"""Predict a synthetic plate with the model, then ask MoI, and diff the two.

The six decisions left on face 288 are hard to read because nothing there can be
varied.  A synthetic plate can be: one conflict pair, two, four, moved about.
This closes the loop -- the same recursion that is scored against face 288 is
run on the little part, and its cut set is compared with the one MoI produced a
few seconds earlier.

    python tests/_scratch/predict_synth.py            # the four plates
    python tests/_scratch/predict_synth.py 1          # one pair only
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
import synth_probe as sp  # noqa: E402
from oracle_mirror import cells  # noqa: E402


def line_of(row):
    _, _, _, _, e, _ = row
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(e["mid"][0]), np.array([0.0, 1.0])
    if abs(d[1]) < 1e-6:
        return "H", float(e["mid"][1]), np.array([1.0, 0.0])
    return "?", 0.0, d


def run_model(regions, tie="right", show=0):
    """Cheapest candidate anywhere; ties by position (right default)."""
    cuts = []
    for _ in range(200):
        best = None
        for k, region in enumerate(regions):
            if len(region) <= 1:
                continue
            for row in ar.candidates(region):
                axis, pos, _d = line_of(row)
                key = round(row[0], 6)
                if tie == "order":
                    # the loader's own order: region, ring, edge
                    cand = (key, 0.0, (k, row[1], row[2]))
                elif tie == "orderrev":
                    cand = (key, 0.0, (-k, -row[1], -row[2]))
                else:
                    second = 0.0 if axis == "V" else 1.0
                    third = -pos if tie == "right" else pos
                    cand = (key, second, third)
                if best is None or cand < best[0]:
                    best = (cand, k, row)
        if best is None:
            break
        if show > 0:
            show -= 1
            rows = sorted(((round(r[0], 1), line_of(r)[0], round(line_of(r)[1], 2))
                           for kk, reg in enumerate(regions) if len(reg) > 1
                           for r in ar.candidates(reg)))
            print("      candidates: %s" % rows[:14])
        _, k, pick = best
        _cost, _ri, _i, _j, e, _span = pick
        axis, pos, d = line_of(pick)
        region = regions[k]
        left, right = ar.split_region(region, e["mid"], d)
        if not left or not right:
            print("  !! degenerate cut at %s %.2f" % (axis, pos))
            break
        regions.pop(k)
        regions.extend([left, right])
        cuts.append((axis, round(pos, 2)))
    return cuts


def model_cells(regions):
    out = []
    for region in regions:
        if len(region) != 1:
            continue
        pts = region[0]["pts"]
        out.append((round(float(pts[:, 0].min()), 1), round(float(pts[:, 0].max()), 1),
                    round(float(pts[:, 1].min()), 1), round(float(pts[:, 1].max()), 1)))
    return sorted(out)


def case(label, holes, pw=240.0, pd=73.5, tie="right"):
    print("=" * 78)
    print(label)
    sp.run(holes, quiet=True, pw=pw, pd=pd)
    got = cells(sp.OUT_OBJ)
    cut_m = sorted({round(b[0], 1) for b in got} | {round(b[1], 1) for b in got})
    cuts_m = [u for u in cut_m if 0.4 < u < pw - 0.4]
    print("  MoI   %2d cells, u cuts %s" % (len(got), cuts_m))

    regions = [ar.load(None, sp.OUT_STP, pick="most_loops")]
    xs = np.concatenate([q["pts"][:, 0] for q in regions[0]])
    ys = np.concatenate([q["pts"][:, 1] for q in regions[0]])
    print("      model sees face %.1f..%.1f x %.1f..%.1f, %d rings"
          % (xs.min(), xs.max(), ys.min(), ys.max(), len(regions[0])))
    cuts = run_model(regions, tie)
    # the model's u is the part's z and its v is the part's x, so a cut at
    # constant model-u is a horizontal (constant z) cut in the part
    mu = sorted(round(p, 1) for a, p in cuts if a == "H")
    mh = sorted(round(p, 1) for a, p in cuts if a == "V")
    print("  model %2d cells, V cuts %s  H cuts %s"
          % (len(model_cells(regions)), mu, mh))
    both = len(set(mu) & set(cuts_m))
    print("  agree on %d of %d vertical cuts" % (both, max(len(cuts_m), len(mu))))


def main():
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    pairs = [(40.0, 45.5), (80.0, 85.5), (120.0, 125.5), (160.0, 165.5)]

    def holes_for(idx, shift=5.5):
        out = []
        for i in idx:
            u, _v = pairs[i]
            out.append((u, 24.5, 15.0, 15.8))
            out.append((u + shift, 49.0, 15.0, 15.8))
        return out

    if which in ("all", "1"):
        case("one pair (upper 40, lower 45.5)", holes_for([0]))
    if which in ("all", "2"):
        case("two pairs, columns 1 and 2", holes_for([0, 1]))
    if which in ("all", "4"):
        case("four pairs", holes_for([0, 1, 2, 3]))
    if which in ("all", "single"):
        case("one hole only (no conflict)", [(120.0, 36.75, 15.0, 15.8)])


if __name__ == "__main__":
    main()
