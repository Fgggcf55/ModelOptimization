"""Two columns, one plate: does the vertical split the slot or does the row pass?

Section 62.7 left exactly one instance of the open question, and it needs a face
small enough that MoI's answer is one number rather than a whole layout:

  column A   slot 187.30-200.70 over square 186.80-202.20
             the square's midpoint is 194.5, the slot's is 194.0 -- 0.5 apart
             on face 288 the reference makes vertical 194.5 STOP at the row, so
             the horizontal cut passes through this slot

  column B   slot 103.30-116.70 over square  96.80-112.20
             the square's midpoint is 104.5, the slot's is 110.0 -- 5.5 apart
             on face 288 the reference runs vertical 110 edge to edge, so this
             slot is SPLIT and no row crosses it

Four small faces, outer ring of 288 plus only the named openings:

  a     column A alone
  b     column B alone
  c     both columns, nothing else      <- the shared context, if there is one
  s     the two slots and no squares    <- which opening even owns a vertical

Reading, all from MoI's own OBJ (export v is flipped: model v = 75 - export v):

  * every vertical, its v-intervals, and whether it reaches both plate edges
  * every row, its u-intervals
  * per slot: is it split by a vertical, crossed by a row, both, or neither

    ./runtime/python.exe tests/_scratch/two_cols.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import moi_oracle2                   # noqa: E402
import vcover                        # noqa: E402
from oracle_mirror import cells      # noqa: E402

STORE = "D:/moi_capture/_oracle/two_cols.json"
OUT = "D:/moi_capture/_oracle"
TOL = 0.4

# openings as (u0, v0) in model coordinates -- matched, never hardcoded by index
SLOT_A = (187.30, 48.60)
SQ_A = (186.80, 8.00)
SLOT_B = (103.30, 48.60)
SQ_B = (96.80, 8.00)

SHOTS = [
    ("a", "column A alone", [SLOT_A, SQ_A]),
    ("b", "column B alone", [SLOT_B, SQ_B]),
    ("c", "both columns", [SLOT_A, SQ_A, SLOT_B, SQ_B]),
    ("s", "the two slots, no squares", [SLOT_A, SLOT_B]),
]


def find(boxes, key):
    for i, o in enumerate(boxes):
        if abs(o["u0"] - key[0]) < 0.01 and abs(o["v0"] - key[1]) < 0.01:
            return i
    raise KeyError("no opening at %s" % (key,))


def to_model(boxes):
    """Export v = 75 - model v, so flip every box back into model coordinates."""
    return [(b[0], b[1], 75.0 - b[3], 75.0 - b[2]) for b in boxes]


def sample(tag, face, timeout=200):
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    stp, obj = "%s/w_%s.stp" % (OUT, tag), "%s/w_%s.obj" % (OUT, tag)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! nothing from MoI for %s" % tag)
        return None
    raw = sorted(cells(obj))
    if not raw:
        return None
    boxes = sorted(to_model(raw))
    vs, hs = vcover.spans_of(boxes)
    return {
        "tag": tag,
        "cells": len(boxes),
        "v": [[x, [[a, b] for a, b in iv], full] for x, iv, full in vs],
        "h": [[y, [[a, b] for a, b in iv]] for y, iv in hs],
        "boxes": [[round(c, 1) for c in b] for b in boxes],
    }


def verdicts(shot):
    """Per slot: split by a vertical, crossed by a row, both, or neither."""
    out = []
    for name, slot in (("A 187.3-200.7", (187.30, 200.70, 48.60, 63.00)),
                       ("B 103.3-116.7", (103.30, 116.70, 48.60, 63.00))):
        u0, u1, v0, v1 = slot
        mid = 0.5 * (u0 + u1)
        inner = [x for x, iv, _ in shot["v"] if u0 + TOL < x < u1 - TOL]
        through = []
        for x, iv, _ in shot["v"]:
            if u0 + TOL < x < u1 - TOL and iv[0][0] <= v0 + TOL and iv[-1][1] >= v1 - TOL:
                through.append(x)
        rows = []
        for y, iv in shot["h"]:
            if v0 + TOL < y < v1 - TOL and any(a < mid < b for a, b in iv):
                rows.append(y)
        out.append((name, inner, through, rows))
    return out


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    boxes = None
    import line_class as lc
    import arc_recursion as ar
    boxes = lc.openings(ar.load(288))

    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    for tag, note, keys in SHOTS:
        if tag in store:
            print("%-3s cached -- %s" % (tag, note))
            continue
        idx = [find(boxes, k) for k in keys]
        print("-" * 78)
        print("%s -- %s   holes %s" % (tag, note, idx))
        sys.stdout.flush()
        res = sample(tag, K.build(outer, [holes[i] for i in idx]))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    for tag, note, _ in SHOTS:
        got = store.get(tag)
        if not got:
            continue
        print("=" * 78)
        print("%s  %s -- %d cells" % (tag, note, got["cells"]))
        print("  verticals:")
        for x, iv, full in got["v"]:
            print("    u %7.2f  %-28s %s"
                  % (x, " ".join("%.1f-%.1f" % (a, b) for a, b in iv),
                     "FULL" if full else "stops"))
        print("  rows:")
        for y, iv in got["h"]:
            print("    v %7.2f  %s" % (y, " ".join("%.1f-%.1f" % (a, b) for a, b in iv)))
        print("  verdict:")
        for name, inner, through, rows in verdicts(got):
            split = "split by %s" % " ".join("%.1f" % x for x in through) if through else "not split"
            cross = "row %s" % " ".join("%.1f" % y for y in rows) if rows else "no row"
            print("    slot %-16s %-24s %s" % (name, split, cross))


if __name__ == "__main__":
    main()
