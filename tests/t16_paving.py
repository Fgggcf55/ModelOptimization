"""T16 - face 288 against MoI, in one place, red if any single thing drifts.

Everything below was measured one piece at a time over forty-seven rounds and
then lived in three separate scratch scripts.  This is the one test that says,
in numbers, what "we reproduce MoI on this face" means:

    the twelve verticals       56 / 110 / 124.5 / 144.5 / 164.5 / 194.5 / 222 /
                               234.5 / 278 / 304.5 / 344.5 / 382
    the two rows               15.7 and 55.8, at the openings' band midlines
    the two deferred verticals 194.5 and 304.5, cut after the 55.8 row, so they
                               stop on it
    the result                 18 cells, and those 18 boxes equal MoI's own
    the invariants             every opening crossed or row-closed; every
                               deferred vertical is the midpoint of an opening

The deferred pair is an input, not a derivation: sections 63 and 64 showed the
choice depends on the order the hole wires arrive in, which no local rule
reproduces.  Change the part, re-solve it (a 4096-subset scan, unique answer),
do not guess.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "app"))
sys.path.insert(0, str(HERE / "_scratch"))

import fblib as fb                      # noqa: E402

S = fb.Suite("t16", "288 一致：18 格 / 12 竖切 / 2 停")

# The part this test grades is an external capture that is not shipped with the repo.
# FB_T16_SRC / FB_T16_REF point at a local copy; without one the test SKIPs instead of
# failing, so a fresh clone's run_all stays clean.
SRC = Path(os.environ.get("FB_T16_SRC") or "D:/moi_capture/p04.stp")
REF_OBJ = Path(os.environ.get("FB_T16_REF") or "D:/moi_capture/batch_rerun/04_后面板.obj")
FACE = 288

VERTICALS = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0,
             304.5, 344.5, 382.0]
WAIT = (194.5, 304.5)
ROWS = [15.7, 55.8]
WANT_ROWS = {55.8: [(164.5, 222.0), (234.5, 344.5)],
             15.7: [(234.5, 278.0), (304.5, 344.5)]}
UNCROSSED = [(242.3, 257.7), (246.8, 262.2), (316.8, 332.2)]


def segments(boxes, v, tol=0.15):
    """The u-spans a row at ``v`` is actually cut over, read off the cells."""
    spans = sorted((b[0], b[1]) for b in boxes
                   if abs(b[2] - v) < tol or abs(b[3] - v) < tol)
    out = []
    for a, b in spans:
        if out and a <= out[-1][1] + tol:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def main():
    if not SRC.is_file():
        print("  [SKIP] 外部参考件缺失：%s（t16 需要本机 p04.stp，跳过本次比对）" % SRC)
        return S.finish()
    S.check("oracle.present", True, str(SRC))

    import arc_recursion as ar
    from forgebridge import paving

    region = ar.load(FACE)
    holes = paving.openings(region)
    S.eq("openings.count", len(holes), 24)

    rows = paving.rows(region, VERTICALS)
    S.eq("rows.count", len(rows), 2)
    for got, want in zip(rows, ROWS):
        S.near("rows.at_%.1f" % want, got, want, 0.05)

    cells = paving.decompose(region, VERTICALS, rows, wait=WAIT)
    boxes = sorted(paving.boxes(cells))
    S.eq("cells.count", len(cells), 18)
    S.eq("boxes.count", len(boxes), 18)

    # the same call twice must give the same paving
    again = sorted(paving.boxes(paving.decompose(region, VERTICALS, rows, wait=WAIT)))
    S.eq("boxes.deterministic", again, boxes)

    # every row, at the place section 62.3 read out of MoI's own export
    for v, want in WANT_ROWS.items():
        got = segments(boxes, v)
        S.eq("row_%.1f.segments" % v, [(round(a, 1), round(b, 1)) for a, b in got], want)

    # the deferred pair really is deferred: above the row one cell spans across
    # the line, below it the line is there and separates two cells
    for u in WAIT:
        above = [b for b in boxes if b[2] >= 55.7 and b[0] < u < b[1]]
        below = [b for b in boxes if b[3] <= 55.9 and b[0] < u < b[1]]
        S.check("wait_%.1f.stops_at_row" % u, bool(above) and not below,
                "above=%s below=%s" % (above, below))

    # every opening is crossed by a line of the plan, or the plan is invalid
    loose = paving.whole(region, VERTICALS, rows)
    S.eq("invariant.no_whole_opening", loose, [])

    # the openings no vertical crosses are exactly the three the rows close
    hit = paving.crossings(region, VERTICALS, rows)
    unserved = sorted((round(o["u0"], 1), round(o["u1"], 1)) for o, h in hit
                      if not [x for x in h if x[0] == "V"])
    S.eq("invariant.uncrossed_three", unserved, UNCROSSED)
    S.check("invariant.uncrossed_are_row_closed",
            all(any(x[0] == "H" for x in h) for o, h in hit
                if (round(o["u0"], 1), round(o["u1"], 1)) in UNCROSSED))

    # the deferred pair must be an opening's midpoint (section 64.1: no orphan lines)
    mids = {round(0.5 * (o["u0"] + o["u1"]), 1) for o in holes}
    S.eq("invariant.waits_are_midpoints",
         sorted(u for u in WAIT if round(u, 1) not in mids), [])

    # dropping the deferred pair must change the answer, or the parameter is dead
    plain = sorted(paving.boxes(paving.decompose(region, VERTICALS, rows, wait=())))
    S.check("wait.matters", plain != boxes, "%d cells without wait" % len(plain))
    S.eq("wait.without_cells", len(plain), 17)

    if REF_OBJ.is_file():
        import replay as rp
        want = rp.ref_boxes()
        S.eq("reference.box_count", len(want), 18)
        S.eq("reference.boxes_equal", sorted(set(boxes) & want) == sorted(want), True)
        S.eq("reference.boxes_extra", sorted(set(boxes) - want), [])
    else:
        S.finding("P4", "参考件缺失，未逐格比对", REF_OBJ)

    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
