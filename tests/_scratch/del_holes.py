"""Does the wait set shrink with the hole, or does it belong to the whole band?

On face 288 the export says exactly two verticals do not reach both plate
edges -- 194.5 and 304.5 -- which is the same pair section 53 found by scoring.
They are cut after the top row, so their extent stops at it.  That is a fact
read off MoI's own OBJ, no model of ours involved, and it is the cleanest
observable of "waiting" there is.

So delete one opening at a time and ask the same question.  If the deferred set
shrinks with the opening, "waiting" is a property of the opening that no
vertical crosses and can be read off locally.  If it stays at two wherever we
delete, or moves somewhere unrelated, it belongs to the band structure of the
whole face.

    python tests/_scratch/del_holes.py [tag ...]
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import moi_oracle2  # noqa: E402
import k_ladder as K  # noqa: E402
import vcover  # noqa: E402
from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

OUT = "D:/moi_capture/_oracle"
STORE = OUT + "/del_holes.json"

# the five openings no reference vertical crosses, plus three controls:
# 166 is a slot the seven-slot face skips, 194.5 is the square under a deferred
# vertical, and the 30.2 circle is the one shape the slot rule does not cover.
SHOTS = [
    ("all", [], "no deletion -- the baseline"),
    ("no250", [7], "delete the 250 slot"),
    ("no254s", [17], "delete the 254.5 square"),
    ("no324s", [12], "delete the 324.5 square"),
    ("no284s", [15], "delete the 284.5 square"),
    ("no104s", [16], "delete the 104.5 square"),
    ("no214s", [19], "delete the 214.5 square"),
    ("no166", [3], "control: delete the 166 slot"),
    ("no194s", [20], "control: delete the square under V194.5"),
    ("nocirc", [10], "control: delete one 30.2 circle"),
]


def sample(tag, drop, timeout=240):
    face = K.face288()
    outer, holes = K.wires_of(face)
    keep = [w for i, w in enumerate(holes) if i not in drop]
    built = K.build(outer, keep)
    stp, obj = "%s/d_%s.stp" % (OUT, tag), "%s/d_%s.obj" % (OUT, tag)
    writer = STEPControl_Writer()
    writer.Transfer(built, STEPControl_AsIs)
    writer.Write(stp)
    if not moi_oracle2.run(stp, obj, timeout=timeout):
        print("  !! nothing from MoI for %s" % tag)
        return None
    vs, hs = vcover.spans(obj)
    return {"tag": tag, "drop": drop, "cells": len(vcover.cells(obj)),
            "verticals": [round(x, 1) for x, _, _ in vs],
            "deferred": [round(x, 1) for x, _, full in vs if not full],
            "rows": [round(y, 1) for y, _ in hs]}


def main():
    want = [a for a in sys.argv[1:] if not a.startswith("-")]
    store = {}
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as fh:
            store = json.load(fh)
    for tag, drop, note in SHOTS:
        if want and tag not in want:
            continue
        if tag in store:
            print("%-9s cached" % tag)
        else:
            print("-" * 72)
            print("%-9s %s" % (tag, note))
            sys.stdout.flush()
            got = sample(tag, drop)
            if got is None:
                continue
            store[tag] = got
            with open(STORE, "w", encoding="utf-8") as fh:
                json.dump(store, fh, indent=1)
        v = store[tag]
        print("   cells %2d  deferred %-22s rows %s"
              % (v["cells"], " ".join("%.1f" % x for x in v["deferred"]) or "-",
                 " ".join("%.1f" % y for y in v["rows"]) or "-"))
    print()
    print("%-9s %5s %-46s %s" % ("tag", "cells", "verticals", "deferred"))
    for tag, _, _ in SHOTS:
        if tag not in store:
            continue
        v = store[tag]
        print("%-9s %5d %-46s %s"
              % (tag, v["cells"], " ".join("%.0f" % x for x in v["verticals"]),
                 " ".join("%.1f" % x for x in v["deferred"]) or "-"))


if __name__ == "__main__":
    main()
