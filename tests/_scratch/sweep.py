"""Rows first, then verticals that only reach the region they are cut in.

Section 48 leaves one input and no rule: which verticals stop at the upper row.
Section 48.4 shows no static predicate separates 278 from 304.5 or 110 from
194.5 -- the two pairs are locally identical -- so the answer has to come from
the order the cuts are made in, not from a property of the face.  The reference
says which order, and it is visible on the drawing: 194.5 and 304.5 **end on**
the row at 55.8, which is a T junction, and a T junction is what a line that
arrives second looks like.  The row got there first.

This file takes that literally and asks the only question left:

    if the row is allowed to win -- if a vertical is shortened whenever the row
    that crosses it already covers the openings it serves -- does the fixed
    point land on 194.5 and 304.5 alone, or does it shorten more?

If it shortens more, the reference's own choice is not the fixed point of
"row wins", and the guard that stops the extra ones is the next thing to find.
Either way the run says which, with numbers.

``_strips.py`` and ``_holes.py`` are the two views this section reads off the
face: what each of the thirteen strips still holds after the verticals, and the
twenty-four openings with their bands.

    ./runtime/python.exe tests/_scratch/sweep.py          face 288
    ./runtime/python.exe tests/_scratch/sweep.py --ladder all 24 rungs
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
STOP = 55.8


def row_wins(boxes, us, rows, top=75.0, stop=STOP):
    """Shorten every vertical the row already covers, until nothing changes.

    A vertical ``u`` is shortened at ``v`` when the row at ``v`` passes over it
    *and* covers every opening above ``v`` that ``u`` serves -- asked with ``u``
    itself taken out of the boundary set, because a line cannot make room for
    itself.  Tops only ever move down, so the walk terminates.
    """
    tops = dict.fromkeys(us, top)
    history = []
    for _ in range(len(us) + 2):
        changed = False
        for u in us:
            for v in rows:
                if v >= tops[u] - 1e-9 or v <= 1.5 + 1e-9:
                    continue
                here = [(x, 1.5, tops[x]) for x in us if tops[x] > v and x != u]
                seg = lc.row_spans(boxes, here, v)
                if not any(a + 1e-9 < u < b - 1e-9 for a, b in seg):
                    continue                     # the row does not pass over u
                above = [o for o in boxes
                         if o["u0"] - 1e-9 <= u <= o["u1"] + 1e-9 and o["v1"] > v + 1e-9]
                if not above:
                    continue
                if not all(any(a - 1e-9 <= o["u0"] and o["u1"] <= b + 1e-9
                               for a, b in seg) for o in above):
                    continue                     # the row leaves something above
                tops[u] = v
                history.append((u, v))
                changed = True
        if not changed:
            break
    return tops, history


def face_288():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    rows = (15.7, 55.8)
    want = rp.ref_boxes()

    tops, hist = row_wins(boxes, us, rows)
    faces, horiz = ex.layout(boxes, us, tops, rows)
    ours = {ex.box(q) for q in faces}
    print("face 288, rows first:")
    print("  shortened %s (%d steps)"
          % (", ".join("%.1f->%.1f" % h for h in hist) or "none", len(hist)))
    print("  %d cells (MoI 18), extents %d/%d"
          % (len(faces), len(ours & want), len(want)))
    print("  rows %s" % ("; ".join("%.1f:%.1f-%.1f" % h for h in horiz) or "-"))
    print("  reference shortens 194.5, 304.5 and cuts "
          "55.8:164.5-222, 234.5-344.5, 15.7:234.5-278, 304.5-344.5")


def ladder():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("\n  %-3s %4s %5s  %s" % ("k", "MoI", "cells", "shortened"))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        boxes = lc.openings(region)
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        rows = sorted(75.0 - v for v in e["v"] if 1e-6 < v < 73.5 - 1e-6)
        if not us:
            continue
        tops, hist = row_wins(boxes, us, rows)
        faces, _ = ex.layout(boxes, us, tops, rows)
        ok = len(faces) == e["cells"]
        hit += 1 if ok else 0
        print("  %-3d %4d %5d  %-6s %s"
              % (k, e["cells"], len(faces), "" if ok else "<--",
                 ", ".join("%.1f" % u for u, _ in hist) or "none"))
    print("\n  %d of %d rungs" % (hit, len(keys)))


def main():
    face_288()
    if "--ladder" in sys.argv:
        ladder()


if __name__ == "__main__":
    main()
