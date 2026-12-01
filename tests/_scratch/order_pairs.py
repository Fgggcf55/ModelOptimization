"""How delicate is the order?  One adjacent swap, nothing else.

63.4 showed five wildly different orders giving 16/17/18 cells.  That alone does
not say whether the file's order is a knife edge or merely one of a family --
if a single adjacent swap kills the 18 cells, then the order has to be read
exactly, and a recursive rule driven by it is worth building; if a swap is
harmless, the order only matters coarsely and the next target should be
something coarser instead.

Three faces, file order with one adjacent pair exchanged:

    s20  swap holes 20 and 21   (the square at 186.8 <-> the square at 156.8)
    s22  swap holes 22 and 23   (the two left-most squares)
    s01  swap holes 0 and 1     (the small hole at 382 <-> slot 222)

    ./runtime/python.exe tests/_scratch/order_pairs.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import two_bands as B                 # noqa: E402

STORE = "D:/moi_capture/_oracle/order_pairs.json"


def swapped(a, b, n=24):
    idx = list(range(n))
    idx[a], idx[b] = idx[b], idx[a]
    return idx


SHOTS = [
    ("s20", "swap 20/21", swapped(20, 21)),
    ("s22", "swap 22/23", swapped(22, 23)),
    ("s01", "swap 0/1", swapped(0, 1)),
]


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    for tag, note, idx in SHOTS:
        if tag in store:
            print("%-4s cached -- %s" % (tag, note))
            continue
        print("-" * 78)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = B.sample(tag, K.build(outer, [holes[i] for i in idx]))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("=" * 78)
    ref_u = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0,
             304.5, 344.5, 382.0]
    for tag, note, _ in SHOTS:
        got = store.get(tag)
        if not got:
            continue
        us = sorted({round(x, 1) for x, _, _ in got["v"]})
        hit = sum(1 for u in ref_u if any(abs(u - x) < 0.05 for x in us))
        cols = [(x, full) for x, _, full in got["v"] if 180.0 < x < 210.0]
        a = ("u %.1f %s" % (cols[0][0], "FULL" if cols[0][1] else "STOPS")
             if cols else "none")
        stopped = " ".join("%.1f" % x for x, _, full in got["v"] if not full) or "-"
        print("%-4s %-12s %2d cells  %2d/12  A: %-16s stopped: %s"
              % (tag, note, got["cells"], hit, a, stopped))


if __name__ == "__main__":
    main()
