"""Eight schedulers, scored on the line set instead of the cell count.

Every attempt so far has varied the *key* -- which of the tied candidates wins --
and section 59 shows that key cannot exist: the tier is 45 wide, and the pairwise
preferences do not compose.  What has never been varied is the *schedule*: which
region the heap hands back next.  A cut retires every opening it crosses, so the
schedule decides which candidate ever gets asked, and section 59.5's flip
(104.5 retires the 110 slot on one face and not on another) is exactly a schedule
difference.

So: four pop orders x two scores, and the score is the set of cut lines, not the
number of boxes.  The reference set is 12 verticals and 2 rows.

    ./runtime/python.exe tests/_scratch/sched8.py
"""
import itertools
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar           # noqa: E402
import hole_retire as hr             # noqa: E402
import primal_recursion as pr        # noqa: E402
import replay as rp                  # noqa: E402
from tier_walk import line_of        # noqa: E402


def area_of(region):
    return abs(pr.area(max(region, key=lambda r: abs(pr.area(r["pts"])))["pts"]))


def pop_index(name, stack):
    if name == "lifo":
        return len(stack) - 1
    if name == "fifo":
        return 0
    if name == "big":
        return max(range(len(stack)), key=lambda k: area_of(stack[k]))
    return max(range(len(stack)), key=lambda k: len(stack[k]))


def run(region, pop="lifo", mode="ring", pairs=True, limit=400):
    ar.COST_MODE = mode
    owner = hr.build_owner(region)
    dead, stack, cells = set(), [region], []
    lines, trace = [], []
    while stack:
        k = pop_index(pop, stack)
        face = stack.pop(k)
        cand = ar.candidates(face) if len(face) > 1 else []
        if pairs and cand:
            for ri, ring in enumerate(face):
                if hr.is_hole(ring):
                    cand = cand + hr.pair_rows(ring, ri)
        rows = []
        for r in cand:
            a, pos = line_of(r[4])
            if a == "?":
                continue
            ring = face[r[1]]
            hid = hr.ring_hid(ring, owner) if hr.is_hole(ring) else -1
            if hid in dead:
                continue
            rows.append(((round(r[0], 6), r[1], r[2]), r, a, pos))
        if not rows or len(lines) >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda x: x[0])
        _, r, a, pos = rows[0]
        m = np.asarray(r[4]["mid"], dtype=float)
        d = np.asarray(r[4]["nrm"], dtype=float)
        d = d / max(float(np.hypot(*d)), 1e-12)
        for ring in face:
            if hr.is_hole(ring) and hr.crossed(ring, m, d):
                h = hr.ring_hid(ring, owner)
                if h is not None:
                    dead.add(h)
        left, right = pr.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        lines.append((a, round(pos, 1)))
        trace.append((a, pos, float(r[0])))
        stack.extend([left, right])
    return lines, cells, trace


def score(lines, ref_lines):
    got = set(lines)
    hit = len(got & ref_lines)
    return hit, len(got - ref_lines), len(ref_lines - got)


def main():
    region = hr.region_288()
    ref = rp.ref_boxes()
    ref_lines = {(a, round(p, 1)) for p, a in rp.REF_ORDER}
    print("reference: %d lines, %d cells" % (len(ref_lines), len(ref)))
    print("%-5s %-5s %4s %6s %5s %5s %5s  %s"
          % ("pop", "cost", "cuts", "cells", "boxes", "hit", "extra", "missing"))
    best = None
    for pop, mode in itertools.product(("lifo", "fifo", "big", "rings"),
                                       ("ring", "ext")):
        lines, cells, trace = run(region, pop, mode)
        ours = {rp.box(c) for c in cells}
        hit, extra, miss = score(lines, ref_lines)
        print("%-5s %-5s %4d %6d %5d %5d %5d  %s"
              % (pop, mode, len(lines), len(cells), len(ours & ref), hit, extra,
                 ["%s%.1f" % x for x in sorted(ref_lines - set(lines))]))
        sys.stdout.flush()
        row = (hit, -miss, -extra, pop, mode, lines, trace)
        if best is None or row[:3] > best[:3]:
            best = row
    hit, _, _, pop, mode, lines, trace = best
    print("\nbest: pop=%s cost=%s  %d/%d lines" % (pop, mode, hit, len(ref_lines)))
    print("cut order:")
    for n, (a, pos, cost) in enumerate(trace, 1):
        print("  %2d  %s%7.1f  cost %10.2f" % (n, a, pos, cost))


if __name__ == "__main__":
    main()
