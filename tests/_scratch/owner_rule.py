"""Three ways to pick the owner, scored on all 24 prefixes.  No MoI.

64.1 proved every vertical belongs to exactly one present opening, so a prefix's
layout is fully described by the *owner set* -- the openings that got a vertical.
64.3 showed the winners in each column cannot be told apart by width, band or
position.  This tests the three obvious process rules against the whole ladder:

  1 first   the first opening in bound order to claim a column keeps it
  2 last    a later arrival in the same column replaces the earlier one
  3 narrow  in each column the narrowest opening is the owner

A column is "the same" when two midpoints are within TOL mm.  For each prefix
the rule's owner set is compared with MoI's (read off the ladder's u list: the
owner is the present opening whose midpoint equals that u).

    ./runtime/python.exe tests/_scratch/owner_rule.py
"""
import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar     # noqa: E402
import line_class as lc        # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
TOL = 0.06
COL = 3.0


def mid(o):
    return round(0.5 * (o["u0"] + o["u1"]), 1)


def moi_owners(boxes, k, us):
    out = set()
    for u in us:
        for i, o in enumerate(boxes[:k]):
            if abs(mid(o) - u) < TOL:
                out.add(i)
                break
    return out


def first(boxes, k):
    lines = []
    own = set()
    for i in range(k):
        m = mid(boxes[i])
        if any(abs(m - x) < COL for x in lines):
            continue
        lines.append(m)
        own.add(i)
    return own


def last(boxes, k):
    owner_of = {}          # line -> opening index
    for i in range(k):
        m = mid(boxes[i])
        near = [x for x in owner_of if abs(m - x) < COL]
        if near:
            del owner_of[near[0]]
        owner_of[m] = i
    return set(owner_of.values())


def narrow(boxes, k):
    groups = []            # list of lists of opening indices
    for i in range(k):
        m = mid(boxes[i])
        for g in groups:
            if abs(mid(boxes[g[0]]) - m) < COL:
                g.append(i)
                break
        else:
            groups.append([i])
    return {min(g, key=lambda i: (boxes[i]["u1"] - boxes[i]["u0"], i)) for g in groups}


def greedy(boxes, k):
    """A line only when the opening is not already crossed by one -- first fit."""
    lines, own = [], set()
    for i in range(k):
        o = boxes[i]
        if any(o["u0"] + TOL < x < o["u1"] - TOL for x in lines):
            continue
        lines.append(mid(o))
        own.add(i)
    return own


RULES = [("first", first), ("last", last), ("narrow", narrow), ("greedy", greedy)]


def main():
    boxes = lc.openings(ar.load(288))
    ladder = json.load(open(LADDER, encoding="utf-8"))
    print("%-6s %5s %5s  %-20s %-20s %-20s %-20s"
          % ("k", "us", "own", "first", "last", "narrow", "greedy"))
    score = {name: 0 for name, _ in RULES}
    used = 0
    for k in range(1, 25):
        got = ladder.get("k_%02d" % k)
        if not got:
            continue
        us = [round(x, 1) for x in got["u"] if 0.0 < x < 425.0]
        truth = moi_owners(boxes, k, us)
        used += 1
        cells = []
        for name, fn in RULES:
            pred = fn(boxes, k)
            same = pred == truth
            score[name] += 1 if same else 0
            cells.append("%2d/%-2d %s" % (len(pred & truth), len(truth),
                                          "OK" if same else " " + str(sorted(pred ^ truth))))
        print("%-6d %5d %5d  %-20s %-20s %-20s %-20s"
              % (k, len(us), len(truth), cells[0], cells[1], cells[2], cells[3]))
    print("-" * 74)
    for name, _ in RULES:
        print("%-8s exact owner set: %d / %d prefixes" % (name, score[name], used))


if __name__ == "__main__":
    main()
