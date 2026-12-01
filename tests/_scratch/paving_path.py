"""The product engine, run against the reference: `forgebridge.paving`.

`paving.py` used to hold only the score of the cheapest-neighbour walk.  It now
holds the decomposition too -- a half-plane split with holes, the rows derived
from the openings, and the four phases -- and this file is the check that the
port did not change any number:

    * face 288, the reference's own twelve verticals: the rows must come out as
      15.7 and 55.8 with nothing told, and the cells must be the cells the
      scratch replay makes;
    * the same face with the two waiting verticals: 18 cells, 18/18 extents;
    * the ladder: the cell count on 24 rungs, rows derived every time;
    * two invariants the engine must satisfy on its own -- the area of the face
      is conserved by every cut, and no cut leaves a piece it still crosses.

Nothing here is a new result.  It is the same result through the shipped module,
which is what makes the port trustworthy; the scratch files stay the place where
new questions are asked.

    ./runtime/python.exe tests/_scratch/paving_path.py
    ./runtime/python.exe tests/_scratch/paving_path.py --ladder
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402
from forgebridge import paving  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
WAITING = (194.5, 304.5)          # the answer on face 288, not a rule (sec 53.4)


def verticals_of():
    return sorted(float(u) for u, _, _ in cm.VERTICALS)


def whole_area(regions):
    return sum(paving._area(r["pts"]) for region in regions for r in region)


def run_checks(region, rows, wait=()):
    """Apply the plan one cut at a time and check the two engine invariants."""
    regions = [region]
    steps = paving.plan(rows, verticals_of(), wait)
    area_ok = twice_ok = 0
    for position, axis, _ in steps:
        before = whole_area(regions)
        paving._apply(regions, position, axis)
        after = whole_area(regions)
        if abs(after - before) <= max(1e-6, abs(before) * 1e-9):
            area_ok += 1
        else:
            print("  !! %s %.1f changed the area %.9f -> %.9f"
                  % (axis, position, before, after))
        crossed = [r for r in regions if len(r) > 1
                   and all(paving.split(r, position, axis))]
        if not crossed:
            twice_ok += 1
        else:
            print("  !! %s %.1f left %d pieces it still crosses"
                  % (axis, position, len(crossed)))
    return len(regions), area_ok == len(steps), twice_ok == len(steps), len(steps)


def face_288():
    region = ar.load(288)
    us = verticals_of()
    rows = paving.rows(region, us)
    print("face 288: rows from the openings -> %s"
          % (", ".join("%.2f" % v for v in rows) or "none"))
    print("          plan -> %s"
          % " ".join("%s%.1f" % (a, p) for p, a, _ in paving.plan(rows, us)))
    want = rp.ref_boxes()

    cells = paving.decompose(region, us)
    got = set(paving.boxes(cells))
    print("\n  no one waits               %2d cells, extents %d/%d, extra %d"
          % (len(cells), len(got & want), len(want), len(got - want)))

    cells_w = paving.decompose(region, us, wait=WAITING)
    got_w = set(paving.boxes(cells_w))
    print("  the reference's two wait   %2d cells, extents %d/%d, extra %d"
          % (len(cells_w), len(got_w & want), len(want), len(got_w - want)))

    regions = [ar.load(288)]
    for position, axis in rp.REF_ORDER:
        rp.apply_line(regions, position, axis)
    replay = {rp.box(r) for r in regions}
    print("\n  product cells == replay cells: %s" % (got_w == replay))

    n, area_ok, once_ok, steps = run_checks(region, rows, WAITING)
    print("  %d cuts, area conserved on all: %s, no piece cut twice: %s"
          % (steps, area_ok, once_ok))
    ok = (len(cells) == 17 and len(got & want) == 13 and len(cells_w) == 18
          and got_w == want and got_w == replay and area_ok and once_ok)
    return ok, rows


def ladder():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("\nladder: MoI's own lines, rows derived from the openings")
    print("  %-4s %4s %5s %5s" % ("k", "MoI", "rows", "ours"))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        us = sorted(float(u) for u in e["u"] if 1.0 < u < 424.0)
        rows = paving.rows(region, us) if us else []
        n = len(paving.decompose(region, us, rows_=rows)) if us else 1
        ok = n == e["cells"]
        hit += 1 if ok else 0
        print("  %-4d %4d %5d %5d %s" % (k, e["cells"], len(rows), n,
                                         "" if ok else "<- differs"))
    print("\n  cells == MoI on %d of %d rungs" % (hit, len(keys)))
    return hit, len(keys)


def main():
    ok, rows = face_288()
    if len(rows) != 2 or abs(rows[0] - 15.7) > 0.01 or abs(rows[1] - 55.8) > 0.01:
        print("  !! the rows are no longer 15.7 and 55.8")
        ok = False

    if "--ladder" in sys.argv:
        hit, _ = ladder()
        ok = ok and hit >= 18
    print("\n%s" % ("PASS" if ok else "FAIL"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
