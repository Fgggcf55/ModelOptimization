"""Where does the reference's second cut sit in the candidate array?

first_fit.py gets the first cut right (V 382.0) and then takes H 55.8, while the
reference takes V 344.5.  Before trying another array order, look at the array
the second cut is chosen from: every usable candidate after the first cut, in
the order the walk visits them, with the three numbers that could rank it --
cost, cut length, and the areas it would produce.

If 344.5 is the longest edge, or the one that halves the region, or simply the
last row, the rule is visible here and no further guessing is needed.
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np

import arc_recursion as ar
import replay


def area_of(region):
    return sum(abs(float(ar.area(q["pts"]))) for q in region)


def rows_of(region):
    """Every candidate that really splits, with its array position."""
    out = []
    for ri, ring in enumerate(region):
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = ar.split_region(region, e["mid"], d)
            if not (trial and len(trial) == 2 and all(trial)):
                continue
            axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
            pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
            a1, a2 = area_of(trial[0]), area_of(trial[1])
            out.append({"ri": ri, "i": i, "j": j, "axis": axis, "pos": pos,
                        "len": span, "a1": a1, "a2": a2})
    return out


def first_split():
    region = ar.load(288)
    for ri in range(1, len(region)):
        for i, j, e, span, cuttable in ar.runs(region[ri]):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = ar.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return region, trial, (e["mid"], d, span, ri, i, j)
    raise SystemExit("no first cut")


def main():
    region, parts, info = first_split()
    mid, d, span, ri, i, j = info
    axis = "V" if abs(d[0]) < 1e-6 else "H"
    pos = float(mid[0]) if axis == "V" else float(mid[1])
    print("first cut: %s %.3f  (ring %d, run %d..%d, span %.3f)" % (axis, pos, ri, i, j, span))
    for k, p in enumerate(parts):
        rows = rows_of(p)
        print("\n-- child %d: %d rings, area %.0f, %d usable candidates"
              % (k, len(p), area_of(p), len(rows)))
        tot = area_of(p) or 1.0
        for n, r in enumerate(rows):
            mark = "  <== REFERENCE" if replay.is_ref(r["axis"], r["pos"]) else ""
            print("  %2d  ring %d  %s %8.3f  len %7.3f  cost-split %5.2f%%/%5.2f%%%s"
                  % (n, r["ri"], r["axis"], r["pos"], r["len"],
                     100.0 * r["a1"] / tot, 100.0 * r["a2"] / tot, mark))


if __name__ == "__main__":
    main()
