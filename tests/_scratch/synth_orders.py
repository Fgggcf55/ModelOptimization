"""On plate G, which child is served next?  Try the three orders in the model.

MoI cuts u30 then u100 and stops: three cells.  The model cuts x30 then something
else.  seek_g.py says x100 is already the first candidate of the x>30 piece, so
the only question is which piece the walk takes next.  Run the model three ways --
first in the list, last in the list, largest area -- and compare the cut order
with MoI's.

    python tests/_scratch/synth_orders.py G
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import os  # noqa: E402

import numpy as np  # noqa: E402

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
import synth_probe  # noqa: E402
from synth_order import CASES  # noqa: E402

OUT_STP = "D:/moi_capture/_oracle/synth_orders.stp"
PRIMAL = os.environ.get("PRIMAL", "1") != "0"


def area_of(region):
    return sum(abs(float(ar.area(q["pts"]))) for q in region)


def is_real(ring, i, j, e):
    """Is the run still the analytic edge itself, both ends included?

    A stitched ring can join two far-apart vertices and tag the join with a real
    edge; the span then matches the edge's length, so the length test passes and
    the fake edge offers a cut that does not exist in the part.
    """
    uv = e.get("uv")
    if uv is None:
        return True
    a, b = uv[0], uv[-1]
    pts = ring["pts"]
    p0, p1 = pts[i], pts[(j + 1) % len(pts)]
    fwd = np.hypot(*(p0 - a)) < 1e-7 and np.hypot(*(p1 - b)) < 1e-7
    rev = np.hypot(*(p0 - b)) < 1e-7 and np.hypot(*(p1 - a)) < 1e-7
    return fwd or rev


def outer_index(region):
    """The outer ring is the largest one; after a split it is not ring 0."""
    return max(range(len(region)),
               key=lambda k: abs(float(ar.area(region[k]["pts"]))))


def first_usable(region):
    skip = outer_index(region)
    for ri in [k for k in range(len(region)) if k != skip]:
        for i, j, e, span, cuttable in ar.runs(region[ri]):
            if not cuttable or not e.get("line"):
                continue
            if PRIMAL and not is_real(region[ri], i, j, e):
                continue
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            trial = pr.split_region(region, e["mid"], d)
            if trial and len(trial) == 2 and all(trial):
                return ri, e, d
    return None


def run(path, order):
    regions = [ar.load(0, path=path, pick="most_loops")]
    cuts = []
    for _ in range(40):
        live = [k for k, r in enumerate(regions) if len(r) > 1 and ar.candidates(r)]
        if not live:
            break
        if order == "first":
            k = live[0]
        elif order == "last":
            k = live[-1]
        else:
            k = max(live, key=lambda i: area_of(regions[i]))
        region = regions[k]
        pick = first_usable(region)
        if pick is None:
            break
        ri, e, d = pick
        axis = "V" if abs(d[0]) < 1e-6 else ("H" if abs(d[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        left, right = pr.split_region(region, e["mid"], d)
        rings = [(round(float(q["pts"][:, 0].min()), 1), round(float(q["pts"][:, 0].max()), 1),
                  round(float(q["pts"][:, 1].min()), 1), round(float(q["pts"][:, 1].max()), 1))
                 for q in region]
        cuts.append((axis, round(pos, 2), k, len(regions), rings, ri))
        regions.pop(k)
        if not left or not right:
            break
        regions.extend([left, right])
    return cuts, regions


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "G"
    pw, pd, holes = CASES[key]
    writer = STEPControl_Writer()
    writer.Transfer(synth_probe.plate(holes, pw, pd), STEPControl_AsIs)
    writer.Write(OUT_STP)
    print("PRIMAL check %s" % ("on" if PRIMAL else "off"))
    for order in ("first", "last", "largest"):
        cuts, regions = run(OUT_STP, order)
        # the model's u is the plate's z and its v is the plate's x
        shown = [("%s%.0f" % (a, p)) for a, p, _, _, _, _ in cuts]
        print("%-8s cuts %s   %d final regions" % (order, shown, len(regions)))
        for a, p, k, n, rings, ri in cuts:
            print("     %s %6.2f  region %d of %d  cut on ring %d  rings %s"
                  % (a, p, k, n, ri, rings))
    print("\nMoI on the same plate: x30, x100  (3 cells)")


if __name__ == "__main__":
    main()
