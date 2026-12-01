"""The vertical is born after the row, so it can only be cut on one side.

63.4 settled the ordering question -- same 24 holes in five orders give 18, 18,
16, 16, 17 cells, and only the file's own order reproduces the reference -- and
the k-ladder in `k_ladder.json` says when each line arrives.  Read it as a story:

    k= 1  the small hole at 382 gives  V382
    k= 2  slot 222                   gives  V222      (= its own midpoint)
    k= 3  slot A                     gives  V194.0    (= its own midpoint!)
    k= 5  slot 138                   gives  the row at 55.8
    k=15  the 365-wide rectangle     gives  the row at 15.7
    k=20                            column A is still 194.0
    k=21  square 186.8-202.2 arrives  column A becomes 194.5

So 194.5 is not chosen over 194.0 by any objective: it *does not exist* until the
square below arrives, and by then two rows are already there.  A vertical born
after a row can only be cut on one side of it -- which is exactly what "STOPS"
means.  This checks the two faces either side of the flip, with extents.

    ./runtime/python.exe tests/_scratch/arrive.py
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K                 # noqa: E402
import two_bands as B                 # noqa: E402

STORE = "D:/moi_capture/_oracle/arrive.json"

SHOTS = [
    ("k20", "holes 0..19, no square at 186.8", list(range(20))),
    ("k21", "holes 0..20, square arrives", list(range(21))),
    ("k22", "holes 0..21", list(range(22))),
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
    for tag, note, _ in SHOTS:
        got = store.get(tag)
        if not got:
            continue
        rows = sorted({round(y, 1) for y, _ in got["h"]})
        print("%-4s %-34s %2d cells  rows %s" % (tag, note, got["cells"], rows))
        for x, iv, full in got["v"]:
            if 150.0 < x < 240.0 or not full:
                print("      u %7.2f  %-22s %s"
                      % (x, " ".join("%.1f-%.1f" % (a, b) for a, b in iv),
                         "FULL" if full else "STOPS"))


if __name__ == "__main__":
    main()
