"""The seven-slot face: which slot gets skipped, and does the skip follow the
slot or the slot's position?

Section 60 came out of the small faces with a rule it could not finish -- an
opening is either crossed by a vertical or closed by a row over its column, one
or the other.  On face 288 five openings take the second branch and only two rows
exist, so the five do not map onto the rows one to one; on the seven-slot face
the accounting is one skipped slot and one row, small enough to enumerate.

Two questions, both cheap on a face this size:

  A  seven slots, six write orders.  If the same slot is skipped every time, the
     skip is a property of the slot; if it moves with the order, it is not.
  B  six slots, dropping one at a time.  This is the same question asked without
     reordering, and it says whether the skip is "the one that survived" or
     "always at this u".

The face is face 288's outer ring plus the seven slots of the upper band
(hole indices 1-7).  Slot centres, file order: 222.0 194.0 166.0 138.0 110.0
278.0 250.0.

    ./runtime/python.exe tests/_scratch/slot7.py
    ./runtime/python.exe tests/_scratch/slot7.py --subsets
"""
import json
import os
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402

STORE = "D:/moi_capture/_oracle/slot7.json"
SLOTS = list(range(1, 8))


def load():
    if os.path.exists(STORE):
        with open(STORE, encoding="utf-8") as handle:
            return json.load(handle)
    return {}


def run(tag, outer, wires, store, note):
    if tag in store:
        print("%-12s cached" % tag)
        return store[tag]
    print("-" * 74)
    print("%s -- %s" % (tag, note))
    sys.stdout.flush()
    res = K.sample(tag, K.build(outer, wires))
    if res:
        store[tag] = res
        with open(STORE, "w", encoding="utf-8") as handle:
            json.dump(store, handle, indent=1, ensure_ascii=False)
    return res


def report(tag, got, centres):
    """Which of the expected slot centres never got a vertical through them."""
    us = got["u"]
    hit = [u for u in centres if any(abs(u - x) <= 0.35 for x in us)]
    miss = [u for u in centres
            if not any(abs(u - x) <= 0.35 for x in us)]
    rows = [v for v in got["v"] if 1.0 < v < 72.0]
    print("%-12s %2d cells  verticals %-42s rows %-14s skipped %s"
          % (tag, got["cells"], " ".join("%.1f" % u for u in us),
             " ".join("%.1f" % v for v in rows) or "-",
             " ".join("%.1f" % u for u in miss) or "none"))


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    cent = [K.wire_centre(face, w) for w in holes]
    seven = [holes[i] for i in SLOTS]
    centres = [round(cent[i][0], 1) for i in SLOTS]
    print("seven slots, file order: %s" % ["%.1f" % c for c in centres])

    order = sorted(range(7), key=lambda k: cent[SLOTS[k]][0])
    store = load()
    shots = [
        ("o_file", seven, "file order"),
        ("o_rev", seven[::-1], "reverse file order"),
        ("o_usort", [seven[k] for k in order], "sorted by u"),
        ("o_udesc", [seven[k] for k in order[::-1]], "sorted by u, descending"),
        ("o_mid", [seven[k] for k in (3, 0, 6, 1, 5, 2, 4)], "shuffled 3 0 6 1 5 2 4"),
        ("o_mid2", [seven[k] for k in (2, 4, 0, 6, 1, 5, 3)], "shuffled 2 4 0 6 1 5 3"),
    ]
    for tag, wires, note in shots:
        got = run(tag, outer, wires, store, note)
        if got:
            report(tag, got, centres)

    if "--subsets" not in sys.argv:
        return
    print("\n" + "=" * 74)
    print("six slots, dropping one at a time")
    for drop in SLOTS:
        keep = [holes[i] for i in SLOTS if i != drop]
        keep_c = [round(cent[i][0], 1) for i in SLOTS if i != drop]
        tag = "d_%03d" % int(cent[drop][0])
        got = run(tag, outer, keep, store, "drop the slot at %.0f" % cent[drop][0])
        if got:
            report(tag, got, keep_c)


if __name__ == "__main__":
    main()
