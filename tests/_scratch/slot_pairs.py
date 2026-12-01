"""Ask MoI which of two flat slots it cuts, with the square band present.

slot_fate.py settles the first half: outer + the thirteen squares + one slot, for
all seven slots, and every one of them gets its own centre vertical (110, 138,
166, 194, 222, 250, 278 all appear).  So none of the four that the reference
leaves alone is geometrically ineligible; on the full face they simply lose.

Losing to what is the question.  This measures it pairwise: the same face with
two slots instead of one.  Three outcomes are possible and all three are
informative --

  both cut     the pair does not compete, something else retires one of them
  lower u cut  the preference is positional
  later hid    the preference is the file order, as the perm probes suggested

Twenty-one pairs at about six seconds each, cached in slot_pairs.json.

    python tests/_scratch/slot_pairs.py
"""
import itertools
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402
from oracle_mirror import cells  # noqa: E402

STORE = "D:/moi_capture/_oracle/slot_pairs.json"
DIRS = "D:/moi_capture/_oracle"
SLOTS = {1: 222.0, 2: 194.0, 3: 166.0, 4: 138.0, 5: 110.0, 6: 278.0, 7: 250.0}
SQUARES = tuple(range(11, 24))


def sample(tag, face, timeout=120):
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    import moi_oracle2
    stp, obj = "%s/%s.stp" % (DIRS, tag), "%s/%s.obj" % (DIRS, tag)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! nothing from MoI for %s" % tag)
        return None
    got = cells(obj)
    us = sorted({round(b[0], 1) for b in got} | {round(b[1], 1) for b in got})
    return {"tag": tag, "cells": len(got), "u": us}


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    pairs = list(itertools.combinations(sorted(SLOTS.items(), key=lambda kv: kv[1]), 2))
    for (h1, u1), (h2, u2) in pairs:
        tag = "p_%03d_%03d" % (int(u1), int(u2))
        if tag in store and store[tag].get("u"):
            continue
        print("%-14s %.0f + %.0f" % (tag, u1, u2))
        sys.stdout.flush()
        wires = [holes[i] for i in SQUARES] + [holes[h1], holes[h2]]
        res = sample(tag, K.build(outer, wires))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("-" * 70)
    print("%-16s %6s  %-8s %-8s  %s" % ("pair", "cells", "first", "second", "note"))
    both = one = 0
    for (h1, u1), (h2, u2) in pairs:
        got = store.get("p_%03d_%03d" % (int(u1), int(u2)))
        if not got:
            continue
        a = any(abs(x - u1) <= 0.3 for x in got["u"])
        b = any(abs(x - u2) <= 0.3 for x in got["u"])
        if a and b:
            both += 1
            note = "both"
        elif a:
            one += 1
            note = "only the lower u"
        elif b:
            one += 1
            note = "only the higher u"
        else:
            note = "neither"
        print("%-16s %6d  %-8s %-8s  %s"
              % ("%.0f/%.0f" % (u1, u2), got["cells"],
                 "yes" if a else "-", "yes" if b else "-", note))
    print("\nboth cut %d, one cut %d" % (both, one))


if __name__ == "__main__":
    main()
