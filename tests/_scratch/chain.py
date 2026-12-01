"""Cumulative, not in groups: which addition flips column A from 194.0 to 194.5?

Section 63.2 gave a sharp negative: bands alone, bands + big rectangle, bands +
circles, bands + right rectangle all keep a FULL vertical at 194.0 -- the slot's
own midpoint.  Only the whole plate produces 194.5 (the square's midpoint) and
only there does it stop at the row.  So the two groups were never the unit; the
answer must be in a cumulative order, and the last piece to arrive is what flips
it.  This walks the additions one at a time and reports column A after each.

  p1  bands + big rectangle + both circles
  p2  p1 + the right-hand rectangle
  p3  p2 + the small 7-wide hole        (= the whole plate, the control)

    ./runtime/python.exe tests/_scratch/chain.py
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
import two_bands as B                 # noqa: E402

STORE = "D:/moi_capture/_oracle/chain.json"
OUT = "D:/moi_capture/_oracle"

BASE = B.SLOTS + B.SQUARES           # 19 holes, the two bands

SHOTS = [
    ("p1", "bands + rect26 + circles", BASE + [8, 9, 10]),
    ("p2", "p1 + rect365", BASE + [8, 9, 10, 11]),
    ("p3", "p2 + small 382", BASE + [8, 9, 10, 11, 0]),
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
            print("%-3s cached -- %s" % (tag, note))
            continue
        print("-" * 78)
        print("%s -- %s   %d holes" % (tag, note, len(idx)))
        sys.stdout.flush()
        res = B.sample(tag, K.build(outer, [holes[i] for i in idx]))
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
        head = ("u %.1f %s" % (cols[0][0], "FULL" if cols[0][2] else "STOPS")
                if cols else "no vertical in column A")
        print("%-3s %-30s %3d cells   A: %s" % (tag, note, got["cells"], head))
        print("    verticals: %s"
              % "  ".join("%.1f%s" % (x, "" if f else "*") for x, _, f in got["v"]))
        print("    rows: %s"
              % "  ".join("v%.1f[%s]" % (y, " ".join("%.1f-%.1f" % (a, b) for a, b in iv))
                          for y, iv in got["h"]))


if __name__ == "__main__":
    main()
