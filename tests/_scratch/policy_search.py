"""Search the policy space of the decompiled recursion against the ladder.

Section 54 established that the *order* the reference cuts in is not the
cheapest-first order, and section 53 that the waiting set is unique but not
derivable.  What is left is the one thing the disassembly will not give us:
the order of a face's edge array, which is built inside ``MakeVertexSplitPolyEdge``
in IwPoly.cpp and is not in the decompilation.

So stop reading and start fitting.  The recursion has a handful of policy
choices that are all visible in ``tessellate2.c``; each combination is a
different machine.  The ladder is 24 statements of what MoI actually produced,
and face 288 is a 25th.  A policy that satisfies all of them is the machine,
whatever the array order turns out to be.

Knobs (all of them real switches in the disassembly):

  cost      which three lengths the score averages (tessellate2.c:1188), and
            whether the three terms are truncated to int before summing
  tie       which edge wins a tie (1220: ``if (best <= cost) continue`` keeps
            the earlier one, so this is *the* unknown)
  push      the order the two halves go on the stack (LIFO, so it decides
            which half is cut next)
  closed    whether a closed edge also offers its two half-lines

Run:  ./runtime/python.exe tests/_scratch/policy_search.py [--top N]
"""

import argparse
import itertools
import json
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar          # noqa: E402
import replay as rp                 # noqa: E402
import row_walk as rw               # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"


def rungs():
    data = json.load(open(LADDER, encoding="utf-8"))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    return [(int(k[2:]), data[k]["cells"]) for k in keys]


def key_for(row, tie):
    """The sort key for one candidate, given the tie rule."""
    cost, ri, i, j, e, span = row
    m = e["mid"]
    if tie == "ring":
        return (round(cost, 6), ri, i)
    if tie == "ring-rev":
        return (round(cost, 6), -ri, i)
    if tie == "pos":
        return (round(cost, 6), i, ri)
    if tie == "u":
        return (round(cost, 6), round(float(m[0]), 4), ri, i)
    if tie == "u-rev":
        return (round(cost, 6), -round(float(m[0]), 4), ri, i)
    if tie == "v":
        return (round(cost, 6), round(float(m[1]), 4), ri, i)
    if tie == "v-rev":
        return (round(cost, 6), -round(float(m[1]), 4), ri, i)
    if tie == "xmin-ymin":
        return (round(cost, 6), round(float(m[0]) - float(e["len"]) / 2, 3), ri, i)
    if tie == "ymin-xmin":
        return (round(cost, 6), round(float(m[1]) - float(e["len"]) / 2, 3),
                round(float(m[0]), 3), ri, i)
    if tie == "xmin-ymin-rev":
        return (round(cost, 6), -round(float(m[0]), 3), -round(float(m[1]), 3), ri, i)
    if tie == "index":
        return (round(cost, 6), ri * 1000 + i)
    if tie == "index-rev":
        return (round(cost, 6), -(ri * 1000 + i))
    raise ValueError(tie)


def area_of(face):
    return abs(ar.area(max(face, key=lambda r: abs(ar.area(r["pts"])))["pts"]))


def take(stack, band):
    """Which face the machine works on next.

    ``lifo`` is what the dump says (``stack[--n]``), and it is the only one that
    makes the anti-stall guard (``local_44e8``, "the previous face had the same
    edge count") mean anything.  The others are here because the dump's stack
    may be a priority queue behind the decompiler's back: a face array with a
    pop-from-the-end accessor looks like a stack either way.
    """
    if band == "lifo":
        return stack.pop()
    if band == "fifo":
        return stack.pop(0)
    if band == "big-first":
        return stack.pop(max(range(len(stack)), key=lambda i: area_of(stack[i])))
    if band == "small-first":
        return stack.pop(min(range(len(stack)), key=lambda i: area_of(stack[i])))
    if band == "rings-first":
        return stack.pop(max(range(len(stack)), key=lambda i: len(stack[i])))
    raise ValueError(band)


def run(region, tie, push, limit=400, band="lifo"):
    """The recursion, with the policy applied.  Returns the cells."""
    cells, stack, cuts = [], [region], 0
    while stack:
        face = take(stack, band)
        rows = ar.candidates(face) if len(face) > 1 else []
        if not rows or cuts >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda r: key_for(r, tie))
        cost, ri, i, j, e, span = rows[0]
        m = e["mid"]
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        left, right = ar.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        cuts += 1
        if push == "lr":
            stack.extend([left, right])
        else:
            stack.extend([right, left])
    return cells


_REGION = {}


def region_288():
    """Loading face 288 costs 1.5 s, so it is done once for the whole grid."""
    if "288" not in _REGION:
        _REGION["288"] = ar.load(288)
    return _REGION["288"]


def score_policy(costmode, integ, cached, tie, push, data, band="lifo"):
    ar.COST_MODE = costmode
    ar.INT_COST = integ
    ar.CACHE_COST = cached
    ar._COST_CACHE.clear()
    hit, diff = 0, []
    for k, want in data:
        region = rw.first_k(region_288(), k)
        ar._COST_CACHE.clear()
        got = len(run(region, tie, push, band=band))
        if got == want:
            hit += 1
        else:
            diff.append((k, want, got))
    ar._COST_CACHE.clear()
    cells = run(region_288(), tie, push, band=band)
    want288 = rp.ref_boxes()
    ours = {rp.box(c) for c in cells}
    exact = len(cells) == 18 and ours == want288
    return hit, exact, len(cells), len(ours & want288), diff


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--top", type=int, default=8)
    p.add_argument("--quick", action="store_true", help="288 only")
    p.add_argument("--cost", default="", help="only these cost modes, e.g. default,ext")
    p.add_argument("--dump", default="", help="write the grid to this json")
    p.add_argument("--ties", default="ring,ring-rev,pos,u,u-rev,v,v-rev,index,index-rev",
                   help="comma separated tie keys; xmin-ymin / ymin-xmin / xmin-ymin-rev "
                        "are the spatial order GetEdges might return")
    p.add_argument("--bands", default="lifo",
                   help="comma separated: lifo,fifo,big-first,small-first,rings-first")
    args = p.parse_args()

    data = [] if args.quick else rungs()
    modes = tuple(args.cost.split(",")) if args.cost else ("ext", "rim", "default")
    grid = list(itertools.product(
        modes,
        (False, True),
        (False, True),
        tuple(args.ties.split(",")),
        ("lr", "rl"),
        tuple(args.bands.split(",")),
    ))
    print("policies: %d   rungs: %d" % (len(grid), len(data)))

    out = []
    for n, (cm, integ, cached, tie, push, band) in enumerate(grid, 1):
        hit, exact, cells, boxes, diff = score_policy(cm, integ, cached, tie, push, data, band)
        out.append((hit, exact, cells, boxes, cm, integ, cached, tie, push, diff))
        if exact or hit >= len(data) - 2:
            print("  [%3d/%d] rungs %2d/%d  %s  cost=%-7s int=%-5s cache=%-5s tie=%-9s push=%s"
                  % (n, len(grid), hit, len(data), "288 EXACT" if exact else "288 %2d cells %2d/18" % (cells, boxes),
                     cm, integ, cached, tie, push), flush=True)

    if args.dump:
        json.dump([dict(rungs=r[0], exact=r[1], cells=r[2], boxes=r[3], cost=r[4],
                        int_cost=r[5], cache=r[6], tie=r[7], push=r[8],
                        diff=r[9]) for r in out],
                  open(args.dump, "w", encoding="utf-8"), indent=1)
        print("wrote %s" % args.dump)
    out.sort(key=lambda r: (-r[0], -r[1]))
    print("\nbest:")
    for r in out[:args.top]:
        print("  rungs %2d/%d  %s  cost=%-7s int=%-5s cache=%-5s tie=%-9s push=%s  %s"
              % (r[0], len(data), "288 EXACT" if r[1] else "288 %2d/%2d" % (r[2], r[3]),
                 r[4], r[5], r[6], r[7], r[8], r[9] if r[9] else ""))
    if not data:
        return


if __name__ == "__main__":
    main()
