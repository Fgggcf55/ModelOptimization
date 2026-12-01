"""Does a band-1 slot get its own vertical when the band-2 squares are present?

On the full face only three of the seven flat slots (110 / 222 / 278) are cut at
their centres; 138, 166, 194 and 250 are not, and the reference's other cuts
happen to pass through four of those four.  So the question is whether a slot is
*never* cut once the squares below it exist, or whether it is cut and the order
decides which three win.

Each shot is outer + the thirteen squares + exactly one slot, so the slot has no
competition of its own kind.  If its centre line shows up every time, the slot is
always a legal cut and the full-face difference is pure ordering.  If it shows up
for 222 but not for 250, the suppression is geometric and belongs to the square
band.

    python tests/_scratch/slot_fate.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402
from oracle_mirror import cells  # noqa: E402

STORE = "D:/moi_capture/_oracle/slot_fate.json"
DIRS = "D:/moi_capture/_oracle"
SLOTS = {1: 222.0, 5: 110.0, 6: 278.0, 7: 250.0, 4: 138.0, 3: 166.0, 2: 194.0}
SQUARES = tuple(range(11, 24))


def sample(tag, face, timeout=180):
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
    vs = sorted({round(b[2], 1) for b in got} | {round(b[3], 1) for b in got})
    print("  %-9s %2d cells  u %s" % (tag, len(got), us))
    print("  %-9s %s        v %s" % ("", " " * len(str(us)), vs))
    sys.stdout.flush()
    return {"tag": tag, "cells": len(got), "u": us, "v": vs}


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    shots = [("s_only", [holes[i] for i in SQUARES], "squares only")]
    for hid, u in SLOTS.items():
        shots.append(("s_%03d" % int(u), [holes[i] for i in SQUARES] + [holes[hid]],
                      "squares + slot at %.0f" % u))

    for tag, wires, note in shots:
        print("-" * 74)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = sample(tag, K.build(outer, wires))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    base = store.get("s_only")
    if not base:
        return
    print("-" * 74)
    print("%-6s %6s %6s  %s" % ("slot", "cells", "own?", "new verticals vs squares only"))
    for hid, u in sorted(SLOTS.items(), key=lambda kv: kv[1]):
        got = store.get("s_%03d" % int(u))
        if not got:
            continue
        new = [x for x in got["u"]
               if not any(abs(x - b) <= 0.3 for b in base["u"])]
        own = any(abs(x - u) <= 0.3 for x in got["u"])
        print("%-6.0f %6d %6s  %s" % (u, got["cells"], "yes" if own else "NO",
                                      ["%.1f" % x for x in new]))


if __name__ == "__main__":
    main()
