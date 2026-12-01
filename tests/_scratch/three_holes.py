"""Which of 222 / 278 / 250 does MoI cut first, on a face that holds only those three?

tier_walk.py walked the reference order cut by cut and found the 3374.96 tier
holds three openings -- hid 1 at u 222, hid 6 at u 278, hid 7 at u 250, all on
the v 55.8 band -- and the reference takes 222 first, then 278, and never 250.
That breaks the descending-by-hid rule that holds for the other nine verticals.

Three readings survive, and they predict three different answers on a small
face made of just these three openings:

    both orders cut 250   -> the rule is still "last written wins", and the
                             retirement bookkeeping in tier_walk was wrong
    both orders cut 222   -> the rule is geometric / edge-numbered, not order
    the cut follows the
    last-written position -> it is the order after all, and the 3374.96 tier
                             is an artefact of how I rebuilt the face

    python tests/_scratch/three_holes.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402
from oracle_mirror import cells  # noqa: E402

STORE = "D:/moi_capture/_oracle/three_holes.json"
DIRS = "D:/moi_capture/_oracle"
WANT = (222.0, 278.0, 250.0)


def pick(face, holes, cent):
    """The three openings on the v 55.8 band, in file order, with their hid."""
    out = []
    for i, (u, v) in enumerate(cent):
        if v < 40.0:
            continue
        if any(abs(u - w) <= 0.6 for w in WANT):
            out.append(i)
    return out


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
    picked = [u for u in us if any(abs(u - w) <= 1.5 for w in WANT)]
    print("  %-9s %2d cells  v %-24s  cut %s"
          % (tag, len(got), vs, ["%.1f" % u for u in picked]))
    sys.stdout.flush()
    return {"tag": tag, "cells": len(got), "u": us, "v": vs, "picked": picked}


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    cent = [K.wire_centre(face, w) for w in holes]
    idx = pick(face, holes, cent)
    print("face 288: three openings on the v 55.8 band, file order")
    for i in idx:
        print("  hid %2d  u %6.1f  v %5.1f" % (i, cent[i][0], cent[i][1]))
    sys.stdout.flush()

    shots = [
        ("t3_base", [holes[i] for i in idx],
         "file order: %s" % [("%.0f" % cent[i][0]) for i in idx]),
        ("t3_rev", [holes[i] for i in idx[::-1]],
         "reverse: %s" % [("%.0f" % cent[i][0]) for i in idx[::-1]]),
    ]

    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)
    for tag, wires, note in shots:
        print("-" * 70)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = sample(tag, K.build(outer, wires))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("-" * 70)
    base, rev = store.get("t3_base"), store.get("t3_rev")
    if base and rev:
        b = base["picked"][:1]
        r = rev["picked"][:1]
        print("base cuts %s, reversed cuts %s" % (b, r))
        if b == r:
            print("=> order does not decide it here; the line is picked by "
                  "something belonging to the opening itself.")
        else:
            print("=> the last-written opening wins, same as the full face.")


if __name__ == "__main__":
    main()
