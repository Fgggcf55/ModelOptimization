"""Run the first-fit model on the same little plate MoI just paved, and diff.

The four synthetic runs in section 32 all cut the low-u hole first, then the
other, and never cut a hole twice.  That is what the walk-the-array reading
predicts.  This closes the loop: load the same STEP, run the same recursion, and
compare the cell sets and the cut positions with what MoI produced.

    python tests/_scratch/synth_check.py A
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import arc_recursion as ar  # noqa: E402
import moi_oracle2  # noqa: E402
import obj_order  # noqa: E402
import primal_recursion as pr  # noqa: E402
import synth_probe  # noqa: E402
from synth_order import CASES  # noqa: E402

OUT_STP = "D:/moi_capture/_oracle/synth_check.stp"
OUT_OBJ = "D:/moi_capture/_oracle/synth_check.obj"


def first_usable(region):
    for ri in range(1, len(region)):
        for i, j, e, span, cuttable in ar.runs(region[ri]):
            if not cuttable or not e.get("line"):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = pr.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return (ri, i, j, e, span)
    return None


def model_cuts(path):
    regions = [ar.load(0, path=path, pick="most_loops")]
    cuts = []
    for _ in range(60):
        live = [(k, r) for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        k, region = live[0]
        pick = first_usable(region)
        if pick is None:
            break
        ri, i, j, e, span = pick
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = pr.split_region(region, e["mid"], d)
        cuts.append((axis, round(pos, 2)))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
    boxes = []
    for r in regions:
        big = max(r, key=lambda q: abs(float(ar.area(q["pts"]))))["pts"]
        boxes.append((round(float(big[:, 0].min()), 1), round(float(big[:, 0].max()), 1),
                      round(float(big[:, 1].min()), 1), round(float(big[:, 1].max()), 1)))
    return cuts, sorted(boxes)


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "G"
    pw, pd, holes = CASES[key]
    writer = STEPControl_Writer()
    writer.Transfer(synth_probe.plate(holes, pw, pd), STEPControl_AsIs)
    writer.Write(OUT_STP)
    moi_oracle2.run(OUT_STP, OUT_OBJ)
    ref = obj_order.cells_in_order(OUT_OBJ)
    u0 = min(q[0] for q in ref)
    v0 = min(q[2] for q in ref)
    ref = sorted((round(q[0] - u0, 1), round(q[1] - u0, 1),
                  round(q[2] - v0, 1), round(q[3] - v0, 1)) for q in ref)
    cuts, mine = model_cuts(OUT_STP)
    print("case %s  holes %s" % (key, holes))
    print("  model cuts %s" % cuts)
    print("  MoI   %d cells  model %d cells" % (len(ref), len(mine)))
    only_ref = [b for b in ref if b not in mine]
    only_mine = [b for b in mine if b not in ref]
    if not only_ref and not only_mine:
        print("  CELL SETS MATCH")
    for b in only_ref:
        print("   MoI only : u %6.1f..%6.1f  v %5.1f..%5.1f" % b)
    for b in only_mine:
        print("   model only: u %6.1f..%6.1f  v %5.1f..%5.1f" % b)


if __name__ == "__main__":
    main()
