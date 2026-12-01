"""Is the 48-permutation just the hole wires' order in the file?

k_ladder's `perm` run proves the key is not geometric: two holes written in a
different order pick different lines (104.5 vs 110.0), and k_pick_3_21 vs
k_pick_21_3 gives 194.5 vs 194.0 for the same pair.  So the permutation §56.6
was missing may simply be the order the hole wires appear in the face.

This asks that on the full face 288: keep all 24 holes, change only their order,
and see whether the 12 verticals move.  Reference is 18 cells / 12 verticals.

    python tests/_scratch/order_wires.py            # base, reversed, u-sorted
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402

STORE = "D:/moi_capture/_oracle/order_wires.json"


def load():
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            return json.load(handle)
    return {}


def compare(store):
    ref = store.get("w_base")
    print("-" * 74)
    if not ref:
        print("no baseline")
        return
    print("%-9s %5s  %s" % ("tag", "cells", "verticals (relative u)"))
    for tag in ("w_base", "w_rev", "w_usort"):
        got = store.get(tag)
        if not got:
            continue
        us = [u for u in got["u"] if 1.0 < u < 424.0]
        same = [u for u in us
                if any(abs(u - r) <= 0.35 for r in ref["u"])]
        print("%-9s %5d  %s   (%d/%d match base)"
              % (tag, got["cells"], ["%.1f" % u for u in us], len(same), len(us)))
    a, b = store.get("w_base"), store.get("w_rev")
    if a and b:
        moved = [u for u in b["u"]
                 if not any(abs(u - r) <= 0.35 for r in a["u"])]
        print("\nreversing the 24 wires moves %d verticals: %s"
              % (len(moved), ["%.1f" % u for u in moved]))
    c = store.get("w_usort")
    if a and c:
        moved = [u for u in c["u"]
                 if not any(abs(u - r) <= 0.35 for r in a["u"])]
        print("u-sorting the 24 wires moves %d verticals: %s"
              % (len(moved), ["%.1f" % u for u in moved]))


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    cent = [K.wire_centre(face, w) for w in holes]
    print("face 288: %d holes, file order" % len(holes))
    print("  file  u: %s" % ["%.1f" % c[0] for c in cent])
    print("  file  v: %s" % ["%.1f" % c[1] for c in cent])
    sys.stdout.flush()

    by_u = sorted(range(len(holes)), key=lambda i: cent[i][0])
    shots = [
        ("w_base", holes, "file order"),
        ("w_rev", holes[::-1], "reverse file order"),
        ("w_usort", [holes[i] for i in by_u],
         "sorted by hole centre u: %s" % ["%.1f" % cent[i][0] for i in by_u]),
    ]

    store = load()
    for tag, wires, note in shots:
        print("-" * 74)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = K.sample(tag, K.build(outer, wires))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)
    compare(store)


if __name__ == "__main__":
    main()
