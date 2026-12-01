"""Is the reference cut set simply the shortest legal one?

Every previous attempt asked *why* this vertical stops and that one does not, and
every static predicate died on 278 versus 304.5 -- two verticals identical with
respect to the rows, one full and one short (section 49.5).  A predicate explains
a value; an optimum explains it without one.  If the reference is the cheapest
legal cut set, then the stopping is a consequence of minimising something, and
"which one stops" has no local answer at all -- which is exactly what the data
has been saying.

Legal, in the same sense the earlier rounds established:

  * the twelve verticals sit at the class representatives (section 44);
  * a vertical may run to the top or stop at a row, and if it stops, the row
    segment it creates is exactly what line_class.row_spans gives for that set
    (sections 48.2 and 48.3);
  * every opening must end up cut, i.e. no cell may lie wholly inside an opening
    (the residue count cut_model.build throws away).

Cost is total drawn length, because that is the only quantity the geometry makes
comparable across verticals and rows without inventing a weight.

    ./runtime/python.exe tests/_scratch/shortest.py
    ./runtime/python.exe tests/_scratch/shortest.py --top 12
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402
from planar import Graph  # noqa: E402

FLOOR, TOP, STOP = 1.5, 75.0, 55.8
ROWS = (15.7, 55.8)


def build_counted(vertical, horizontal, index=288):
    """Cells, plus how many were thrown away for lying inside an opening."""
    _, (outer, holes, _frame) = ex.loops(index)
    g = Graph()
    g.add_loop(outer)
    for h in holes:
        g.add_loop(h)
    for u, v0, v1 in vertical:
        g.add_segment((u, v0), (u, v1))
    for v, u0, u1 in horizontal:
        g.add_segment((u0, v), (u1, v))
    boxes = [(h[:, 0].min() - 1e-6, h[:, 0].max() + 1e-6,
              h[:, 1].min() - 1e-6, h[:, 1].max() + 1e-6) for h in holes]
    outer_area = abs(ar.area(outer))

    def inside_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    kept, dropped = [], 0
    for f in g.faces():
        a = abs(g.area(f))
        if a <= 1e-6 or a >= 0.999 * outer_area:
            continue
        if inside_hole(f):
            dropped += 1
            continue
        kept.append(f)
    return kept, dropped


def cost(us, tops, rows):
    v = sum(tops[u] - FLOOR for u in us)
    return v


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    reach = [u for u in us
             if any(o["v1"] > STOP + 1e-6 and o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6
                    for o in boxes)]
    want = rp.ref_boxes()
    print("face 288: %d verticals, %d can stop at %.1f, %d stop-sets"
          % (len(us), len(reach), STOP, 1 << len(reach)))

    rows_by = []
    for mask in range(1 << len(reach)):
        tops = dict.fromkeys(us, TOP)
        for i, u in enumerate(reach):
            if mask >> i & 1:
                tops[u] = STOP
        horiz = ex.spans(boxes, us, tops, ROWS)
        total = cost(us, tops, ROWS) + sum(b - a for _v, a, b in horiz)
        rows_by.append(dict(
            mask=mask, short=tuple(sorted(u for u in reach if tops[u] < TOP)),
            total=total, horiz=tuple(horiz), tops=dict(tops)))

    # Cheapest first, then build only until enough legal sets are known.  A
    # build costs 0.42 s, so asking all 1024 is fifteen minutes for an answer
    # that lives at the bottom of the cost list.
    rows_by.sort(key=lambda r: r["total"])
    legal = []
    seen = 0
    for r in rows_by:
        seen += 1
        faces, residue = build_counted([(u, FLOOR, r["tops"][u]) for u in us], r["horiz"])
        r["cells"], r["residue"] = len(faces), residue
        r["hit"] = len({ex.box(q) for q in faces} & want)
        if residue == 0:
            legal.append(r)
        if len(legal) >= 12:
            break
    print("  built %d cheapest stop-sets, %d legal (no opening left uncut)"
          % (seen, len(legal)))
    print("\n  cheapest legal cut sets:")
    for r in legal:
        print("    %8.2f  %2d cells  extents %2d/%d  short %-18s rows %s"
              % (r["total"], r["cells"], r["hit"], len(want),
                 ", ".join("%.1f" % u for u in r["short"]) or "none",
                 "; ".join("%.1f:%.1f-%.1f" % h for h in r["horiz"]) or "-"))

    ref = [r for r in rows_by if r["short"] == (194.5, 304.5)]
    if ref:
        r = ref[0]
        rank = sum(1 for q in legal if q["total"] < r["total"] - 1e-9)
        print("\n  reference: %.2f total, %d cells, extents %d/%d, rank %d of %d built"
              % (r["total"], r["cells"], r["hit"], len(want), rank + 1, len(legal)))

    by18 = [r for r in legal if r["cells"] == 18]
    print("  legal AND 18 cells: %d" % len(by18))
    if by18:
        best = min(by18, key=lambda r: r["total"])
        print("    cheapest such: %.2f, extents %d/%d, short %s"
              % (best["total"], best["hit"], len(want),
                 ", ".join("%.1f" % u for u in best["short"]) or "none"))


if __name__ == "__main__":
    main()
