"""Four phases instead of a position table, and what the fourth phase cannot do.

Section 52 ended with an order that names its own members: `V10 < 55.8 <
{194.5, 304.5} < 15.7`.  That is a description of one face, not a rule.  This
file turns it into phases -- and finds that the phases are right but the set of
lines that wait for the row is still not derivable from the openings.

    phase A   every vertical that does not wait      (cut full height)
    phase B   the top row                            (splits the plate)
    phase C   the verticals that wait                (stop at the row by construction)
    phase D   the remaining rows, top down           (15.7 after 55.8)

Nothing in that sequence is a position, and phase C's extent is not chosen: a
line applied after phase B is applied to regions whose top edge *is* the row, so
it stops there because there is nothing above it to cut (section 52.1).

Two things this file settles:

  * the two rows `row_walk` predicts at 15.7 and 20.2 cut the same segments --
    they are one row seen twice.  Keeping both cut the same place twice and cost
    a cell on the ladder; de-duplicated, the phase order matches MoI on 18 of 24
    rungs, against 17 before.
  * which verticals wait is *not* a function of the openings.  On face 288 not
    one opening starts above 55.8, so "does the column still hold a hole above
    the row" is false for all twelve and the test is vacuous: waiting everyone
    gives 16 cells, waiting no one gives 17, and the answer is 18.

    ./runtime/python.exe tests/_scratch/phase_order.py
    ./runtime/python.exe tests/_scratch/phase_order.py --ladder
    ./runtime/python.exe tests/_scratch/phase_order.py --search
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
EPS = 1e-6


def live_rows(boxes, rows, us):
    """Rows that cut something, with the ones that cut the same thing merged.

    `row_walk` predicts a row per band of openings, and two bands can share a
    row: on face 288 the rows at 15.7 and 20.2 cut exactly the same segments, so
    they are one row seen twice.  Keeping both cuts the same place twice.
    """
    out, seen = [], set()
    for v in sorted(rows):
        cov = tuple((round(a, 1), round(b, 1))
                    for a, b in lc.row_spans(boxes, [(u, 0.0, 75.0) for u in us], v))
        if not cov or cov in seen:
            continue
        seen.add(cov)
        out.append(v)
    return out


def needs_above(boxes, u, v):
    """Does the column at ``u`` hold a closed opening that starts above ``v``?

    An opening that straddles the row is cut by it into two notches and needs no
    vertical; one that starts above the row stays whole, so a vertical has to be
    there before the row is cut.
    """
    return any(o["u0"] + EPS < u < o["u1"] - EPS and o["v0"] > v + EPS
               for o in boxes)


def plan(rows, us, defer):
    if not rows:                          # nothing to wait for: straight verticals
        return [(u, "V", "A") for u in us if u not in defer]
    out = [(u, "V", "A") for u in us if u not in defer]
    out.append((max(rows), "H", "B"))
    out += [(u, "V", "C") for u in sorted(defer)]
    out += [(v, "H", "D") for v in sorted(rows, reverse=True) if v < max(rows) - EPS]
    return out


def run(region, rows, us, defer=()):
    defer = set(defer)
    regions = [region]
    for pos, axis, _ in plan(rows, us, defer):
        rp.apply_line(regions, pos, axis)
    return regions


def score(regions):
    ours = {rp.box(r) for r in regions}
    want = rp.ref_boxes()
    return len(regions), len(ours & want), len(want), len(ours - want)


def face_288(verbose=True):
    region = ar.load(288)
    boxes = lc.openings(region)
    rows = live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]],
                     [u for u, _, _ in cm.VERTICALS])
    us = sorted(u for u, _, _ in cm.VERTICALS)
    print("face 288: %d rows after de-dup (%s), %d verticals"
          % (len(rows), ", ".join("%.1f" % v for v in rows), len(us)))
    print("  %-28s %6s %8s %6s" % ("order", "cells", "extents", "extra"))
    cases = [
        ("no one waits (all early)", set()),
        ("everyone waits", set(us)),
        ("the reference's two wait", {194.5, 304.5}),
    ]
    ok = False
    for tag, defer in cases:
        regions = run(region, rows, us, defer)
        n, hit, want, extra = score(regions)
        print("  %-28s %6d %8s %6d" % (tag, n, "%d/%d" % (hit, want), extra))
        if hit == want and n == 18:
            ok = True
    return ok


def search(verbose=True):
    """Which sets of waiting verticals reach 18 cells and 18 extents?"""
    region = ar.load(288)
    boxes = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = live_rows(boxes, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    want = rp.ref_boxes()
    good = []
    for bits in range(1 << len(us)):
        defer = {u for i, u in enumerate(us) if bits >> i & 1}
        regions = run(region, rows, us, defer)
        ours = {rp.box(r) for r in regions}
        if len(regions) == 18 and len(ours & want) == len(want):
            good.append(tuple(sorted(defer)))
    print("\n  %d of %d waiting sets reach 18 cells and 18/18 extents"
          % (len(good), 1 << len(us)))
    for s in good:
        print("    %s" % (", ".join("%.1f" % u for u in s) or "none"))
    return len(good)


def ladder(verbose=True):
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("\nladder: MoI's own lines, four phases, no waiting verticals")
    print("  %-4s %4s %5s %5s %6s" % ("k", "MoI", "rows", "ours", ""))
    hit = both = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        boxes = lc.openings(region)
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        raw = [v for v in (75.0 - x for x in e["v"]) if EPS < v < 73.5 - EPS]
        rows = live_rows(boxes, raw, us) if raw and us else []
        n = len(run(region, rows, us))
        # what the same lines give if two rows at the same place are both kept
        n_dup = len(run(region, raw, us)) if raw and us else n
        ok = n == e["cells"]
        hit += 1 if ok else 0
        both += 1 if n_dup == e["cells"] else 0
        print("  %-4d %4d %5d %5d %6s" % (k, e["cells"], len(rows), n,
                                          "" if ok else "<- differs"))
    print("\n  de-duplicated rows: %d of %d;  both rows kept: %d of %d"
          % (hit, len(keys), both, len(keys)))
    return hit, len(keys)


def main():
    ok = face_288()
    if "--search" in sys.argv:
        ok = ok and search() == 1
    if "--ladder" in sys.argv:
        hit, n = ladder()
        ok = ok and hit >= 17
    print("\n%s" % ("PASS" if ok else "FAIL"))


if __name__ == "__main__":
    main()
