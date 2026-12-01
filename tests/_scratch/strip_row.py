"""One strip at a time, asked of MoI: when does the row appear?

Section 60.4 got 12 of 13 strips from a topological rule -- a horizontal cut
separates a strip only when the material it crosses reaches a wall -- and the
one exception is the strip holding two 30.2 circles.  A rule fitted to our own
split() is worth nothing; the question has to go to MoI on a face so small that
the answer is one number.

Four faces, each the plate's outer ring plus a handful of openings, nothing else
to compete with (hole indices on face 288: 2 = slot at 194, 1 = slot at 222,
10 = the 30.2 circle at 312, 8 = the 60-wide hole at 86):

  a  one slot, alone            the smallest face that can show a row at all
  b  one 30.2 circle, alone     the shape that broke the rule in 60.4
  c  two slots, side by side    does a second opening change either row
  d  one slot + one circle      does the wide shape dominate the narrow one

For each: the cells MoI produces, where their edges fall, and whether any edge
lands between v = 40 and 70 -- which is the row, or its absence.

    ./runtime/python.exe tests/_scratch/strip_row.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import moi_oracle2                   # noqa: E402
from oracle_mirror import cells      # noqa: E402

STORE = "D:/moi_capture/_oracle/strip_row.json"
OUT = "D:/moi_capture/_oracle"

SLOT = 2        # 187.3-200.7, the slot vertical 194.5 passes through
SLOT2 = 1       # 214.3-229.7
CIRCLE = 10     # 296.9-327.1, 30.2 across


def sample(tag, face, timeout=180):
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    stp, obj = "%s/r_%s.stp" % (OUT, tag), "%s/r_%s.obj" % (OUT, tag)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! nothing from MoI for %s" % tag)
        return None
    boxes = sorted(cells(obj))
    if not boxes:
        return None
    edges_u = sorted({round(b[0], 1) for b in boxes} | {round(b[1], 1) for b in boxes})
    edges_v = sorted({round(b[2], 1) for b in boxes} | {round(b[3], 1) for b in boxes})
    return {"tag": tag, "cells": len(boxes), "cells_u": edges_u, "cells_v": edges_v,
            "boxes": [[round(x, 1) for x in b] for b in boxes]}


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    shots = [
        ("a_slot", [SLOT], "one slot alone"),
        ("b_circle", [CIRCLE], "one 30.2 circle alone"),
        ("c_two_slots", [SLOT, SLOT2], "two slots side by side"),
        ("d_slot_circle", [SLOT, CIRCLE], "one slot + one circle"),
        ("e_all_slots", list(range(1, 8)), "the whole upper band, no squares"),
        ("f_all_squares", list(range(11, 24)), "the whole lower band, no slots"),
    ]
    for tag, idx, note in shots:
        if tag in store:
            print("%-14s cached" % tag)
            continue
        print("-" * 74)
        print("%s -- %s" % (tag, note))
        sys.stdout.flush()
        res = sample(tag, K.build(outer, [holes[i] for i in idx]))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("-" * 74)
    print("%-14s %5s  %-38s %-26s %s"
          % ("face", "cells", "u edges", "v edges", "edge in 40-70"))
    for tag, _, _ in shots:
        got = store.get(tag)
        if not got:
            continue
        mid = [v for v in got["cells_v"] if 40.0 <= v <= 70.0]
        print("%-14s %5d  %-38s %-26s %s"
              % (tag, got["cells"],
                 " ".join("%.1f" % u for u in got["cells_u"]),
                 " ".join("%.1f" % v for v in got["cells_v"]),
                 "yes %s" % " ".join("%.1f" % v for v in mid) if mid else "no"))


if __name__ == "__main__":
    main()
