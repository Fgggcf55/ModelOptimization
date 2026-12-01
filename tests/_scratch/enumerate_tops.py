"""Which verticals are allowed to stop at the row -- and is the answer unique?

The reference's cut set is now fully reproducible from one input: the set of
verticals that stop at 55.8.  Given that set, every row segment follows from
line_class.row_spans and the eighteeen cells follow from cut_model.build with no
further choice (section 48).  So the whole of face 288 reduces to twelve yes/no
questions -- does this vertical reach the top, or stop at the upper row?

This enumerates all of them and keeps the ones that reproduce the reference's
eighteen cells exactly.  If the answer is a single set, the cell count decides
and the rule only has to produce that set.  If many sets pass, the cell count
does not decide, and the choice has to come from somewhere else -- either way
the next question is settled by this run rather than guessed at.

    ./runtime/python.exe tests/_scratch/enumerate_tops.py
    ./runtime/python.exe tests/_scratch/enumerate_tops.py --all   12 bits
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402

FLOOR, TOP, STOP = 1.5, 75.0, 55.8
ROWS = (15.7, 55.8)


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def layout(boxes, us, tops, rows=ROWS):
    vertical = [(u, FLOOR, tops[u]) for u in us]
    horizontal = []
    for v in rows:
        here = [(u, FLOOR, tops[u]) for u in us if tops[u] > v]
        horizontal += [(v, a, b) for a, b in lc.row_spans(boxes, here, v)]
    _, faces, _ = cm.build(vertical=vertical, horizontal=horizontal)
    return faces, horizontal


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    want = rp.ref_boxes()

    # only a vertical that serves something above the row can stop at it
    reach = [u for u in us
             if any(o["v1"] > STOP + 1e-6 and o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6
                    for o in boxes)]
    bits = us if "--all" in sys.argv else reach
    print("face 288: %d verticals, %d reach above %.1f, %d masks"
          % (len(us), len(bits), STOP, 1 << len(bits)))

    base = dict.fromkeys(us, TOP)
    faces, horiz = layout(boxes, us, base)
    print("  all full: %d cells, extents %d/%d" % (
        len(faces), len({box(q) for q in faces} & want), len(want)))

    hits = []
    for mask in range(1 << len(bits)):
        tops = dict(base)
        for i, u in enumerate(bits):
            if mask >> i & 1:
                tops[u] = STOP
        try:
            faces, horiz = layout(boxes, us, tops)
        except Exception:                            # noqa: BLE001
            continue
        if len(faces) != 18:
            continue
        hit = len({box(q) for q in faces} & want)
        if hit == 18:
            hits.append((tuple(sorted(u for u in bits if tops[u] < TOP)), horiz))
    print("\n  %d masks give 18 cells and 18 extents" % len(hits))
    seen = set()
    for short, horiz in hits:
        key = (short, tuple(horiz))
        if key in seen:
            continue
        seen.add(key)
        print("    short %-28s rows %s"
              % (", ".join("%.1f" % u for u in short) or "none",
                 "; ".join("%.1f:%.1f-%.1f" % h for h in horiz)))
    sets = {h[0] for h in hits}
    print("\n  %d distinct short sets, %d distinct row layouts"
          % (len(sets), len({tuple(h[1]) for h in hits})))
    if len(sets) > 1:
        common = set.intersection(*[set(s) for s in sets])
        extra = [sorted(set(s) - common) for s in sets]
        print("  always short: %s" % (", ".join("%.1f" % u for u in sorted(common)) or "none"))
        print("  free: %s" % sorted({u for e in extra for u in e}))


if __name__ == "__main__":
    main()
