"""How much context does 194.5 need before it stops at the row?

Section 63 found that the two slots behave the same way on a small face: both get
split by a vertical, and no row appears at all.  So the 0.5 / 5.5 offset is not
the reason one waits on face 288 and the other does not -- the reason has to live
in the rest of the plate.  This adds the plate back one group at a time and asks
after each step the only question that matters:

    does the column-A vertical exist, and is it FULL or does it stop?

  g   both bands, nothing else        seven slots + twelve squares
  h   g + the big 60-wide rectangle   the 26-86 opening
  i   g + the two 30.2 circles        the shapes that broke 60.4
  j   g + the right-hand rectangle    the 365.3-415.7 opening and the small one
  k   everything                      face 288 itself, as the control

    ./runtime/python.exe tests/_scratch/two_bands.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import moi_oracle2                   # noqa: E402
import two_cols as T                 # noqa: E402
import vcover                        # noqa: E402
from oracle_mirror import cells      # noqa: E402
import arc_recursion as ar            # noqa: E402
import line_class as lc              # noqa: E402

STORE = "D:/moi_capture/_oracle/two_bands.json"
OUT = "D:/moi_capture/_oracle"

SLOTS = [1, 2, 3, 4, 5, 6, 7]
SQUARES = list(range(12, 24))

SHOTS = [
    ("g", "both bands", SLOTS + SQUARES),
    ("h", "bands + big rectangle", SLOTS + SQUARES + [8]),
    ("i", "bands + two circles", SLOTS + SQUARES + [9, 10]),
    ("j", "bands + right rectangle", SLOTS + SQUARES + [0, 11]),
    ("k", "the whole plate", list(range(24))),
]


def sample(tag, face, timeout=240):
    from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs
    stp, obj = "%s/b_%s.stp" % (OUT, tag), "%s/b_%s.obj" % (OUT, tag)
    writer = STEPControl_Writer()
    writer.Transfer(face, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! nothing from MoI for %s" % tag)
        return None
    raw = sorted(cells(obj))
    if not raw:
        return None
    boxes = sorted(T.to_model(raw))
    vs, hs = vcover.spans_of(boxes)
    return {"tag": tag, "cells": len(boxes),
            "v": [[x, [[a, b] for a, b in iv], full] for x, iv, full in vs],
            "h": [[y, [[a, b] for a, b in iv]] for y, iv in hs],
            "boxes": [[round(c, 1) for c in b] for b in boxes]}


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            store = json.load(handle)

    for tag, note, idx in SHOTS:
        if tag in store:
            print("%-2s cached -- %s" % (tag, note))
            continue
        print("-" * 78)
        print("%s -- %s   %d holes" % (tag, note, len(idx)))
        sys.stdout.flush()
        res = sample(tag, K.build(outer, [holes[i] for i in idx]))
        if res:
            store[tag] = res
            with open(STORE, "w", encoding="utf-8") as handle:
                json.dump(store, handle, indent=1, ensure_ascii=False)

    print("=" * 78)
    for tag, note, _ in SHOTS:
        got = store.get(tag)
        if not got:
            continue
        cols = [(x, iv, full) for x, iv, full in got["v"] if 180.0 < x < 210.0]
        tag_col = ("u %.1f %s" % (cols[0][0], "FULL" if cols[0][2] else "STOPS")
                   if cols else "no vertical in column A")
        rows = " ".join("v%.1f[%s]" % (y, " ".join("%.1f-%.1f" % (a, b) for a, b in iv))
                        for y, iv in got["h"]) or "-"
        print("%-2s %-28s %3d cells   A: %-18s rows: %s"
              % (tag, note, got["cells"], tag_col, rows))
        print("     verticals: %s"
              % "  ".join("%.1f%s" % (x, "" if f else "*") for x, _, f in got["v"]))


if __name__ == "__main__":
    main()
