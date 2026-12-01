"""Same 24 holes, five orders: is the paving a function of the geometry at all?

Section 63.3 compared two faces that hold *exactly* the same 24 openings and
differ only in the order the opening wires were handed to the face:

    file order (0..23)           18 cells, column A = 194.5 STOPS
    slots, squares, then the rest 17 cells, column A = 194.0 FULL

Same geometry, different answer.  That would make the "wait" of 62.5 a property
of the *input order*, not of the shape -- which also explains why no global
objective could ever pick it (62.4).  Before believing that, order has to be the
only variable: five orders over the same 24 holes, nothing else touched.

    ./runtime/python.exe tests/_scratch/order_full.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import two_cols as T                 # noqa: E402
import two_bands as B                 # noqa: E402
import arc_recursion as ar            # noqa: E402
import line_class as lc              # noqa: E402

STORE = "D:/moi_capture/_oracle/order_full.json"

REF_U = [56.0, 110.0, 124.5, 144.5, 164.5, 194.5, 222.0, 234.5, 278.0, 304.5,
         344.5, 382.0]


def orders(boxes):
    """Hole indices in five different orders, geometry untouched."""
    by_u = sorted(range(len(boxes)), key=lambda i: boxes[i]["u0"])
    by_v = sorted(range(len(boxes)), key=lambda i: -boxes[i]["v1"])
    upper = [i for i in by_u if boxes[i]["v0"] > 30]
    lower = [i for i in by_u if boxes[i]["v0"] <= 30]
    return [
        ("file", "file order 0..23", list(range(len(boxes)))),
        ("rev", "reversed", list(range(len(boxes)))[::-1]),
        ("usort", "sorted by u", by_u),
        ("lowup", "lower band first, then upper", lower + upper),
        ("uplow", "upper band first, then lower", upper + lower),
    ]


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    boxes = lc.openings(ar.load(288))
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    for tag, note, idx in orders(boxes):
        if tag in store:
            print("%-6s cached -- %s" % (tag, note))
            continue
        print("-" * 78)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = B.sample(tag, K.build(outer, [holes[i] for i in idx]))
        if res:
            res["order"] = idx
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("=" * 78)
    print("%-6s %-32s %5s %6s %s" % ("order", "note", "cells", "u hit", "column A / deferred"))
    for tag, note, _ in orders(boxes):
        got = store.get(tag)
        if not got:
            continue
        us = sorted({round(x, 1) for x, _, _ in got["v"]})
        hit = sum(1 for u in REF_U if any(abs(u - x) < 0.05 for x in us))
        cols = [(x, full) for x, _, full in got["v"] if 180.0 < x < 210.0]
        a = ("u %.1f %s" % (cols[0][0], "FULL" if cols[0][1] else "STOPS")
             if cols else "none")
        stopped = " ".join("%.1f" % x for x, _, full in got["v"] if not full) or "-"
        print("%-6s %-32s %5d %3d/12  %-18s stopped: %s"
              % (tag, note, got["cells"], hit, a, stopped))


if __name__ == "__main__":
    main()
