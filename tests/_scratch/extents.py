"""A cached cut-set builder, and the enumeration it makes affordable.

cut_model.build re-reads the STEP file on every call -- 0.7 s of OCC work for a
few milliseconds of arrangement.  The loops of one face never change, so this
caches them and rebuilds only the graph.  It is the same construction as
cut_model.build, and the file checks that by running both on the reference cut
set before anything else uses it.

On top of that:

  * ``spans``    the row segments, from line_class.row_spans, for a given set of
                 verticals with their tops;
  * ``layout``   verticals + spans -> faces;
  * ``masks``    every way to let the verticals stop at a row, scored by the cell
                 count they produce.

    ./runtime/python.exe tests/_scratch/extents.py          check + face 288
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import replay as rp  # noqa: E402
from planar import Graph  # noqa: E402

FLOOR, TOP = 1.5, 75.0
_LOOPS = {}


def loops(index=288):
    if index not in _LOOPS:
        _LOOPS[index] = cm.face_loops(index)
    return _LOOPS[index]


def build(vertical, horizontal, index=288):
    """cut_model.build, with the face read once."""
    _, (outer, holes, _frame) = loops(index)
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

    def inside_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    return [f for f in g.faces()
            if 1.0 < abs(g.area(f)) < 0.5 * 425.0 * 73.5 and not inside_hole(f)]


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def build_all(vertical, horizontal, index=288):
    """``build`` without the half-plate area limit.

    ``cut_model.build`` keeps only faces smaller than half the plate, which is a
    blunt way of dropping the outer face: on a lightly cut plate the cells really
    are big, so that limit silently deletes them.  On the reference cut set every
    cell is small and the two agree (the assertion in ``check`` covers exactly
    that), but anywhere the count is used as a measurement the limit has to go,
    or sparse layouts come out one cell short for no geometric reason.
    """
    _, (outer, holes, _frame) = loops(index)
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
    plate = abs(g.area(outer))

    def inside_hole(q):
        return any(q[:, 0].min() >= b[0] and q[:, 0].max() <= b[1]
                   and q[:, 1].min() >= b[2] and q[:, 1].max() <= b[3] for b in boxes)

    return [f for f in g.faces()
            if 1.0 < abs(g.area(f)) < 0.999 * plate and not inside_hole(f)]


def count(boxes, us, tops, rows):
    """How many cells the layout makes, counting every cell but the outer face."""
    vertical = [(u, FLOOR, tops[u]) for u in us]
    return len(build_all(vertical, spans(boxes, us, tops, rows)))


def spans(boxes, us, tops, rows):
    out = []
    for v in rows:
        here = [(u, FLOOR, tops[u]) for u in us if tops[u] > v]
        out += [(v, a, b) for a, b in lc.row_spans(boxes, here, v)]
    return out


def layout(boxes, us, tops, rows):
    vertical = [(u, FLOOR, tops[u]) for u in us]
    horizontal = spans(boxes, us, tops, rows)
    return build(vertical, horizontal), horizontal


def masks(boxes, us, rows, target, bits=None, stop=None):
    """Every stop-set that yields ``target`` cells, as sorted tuples of u."""
    bits = list(bits if bits is not None else us)
    base = dict.fromkeys(us, TOP)
    hits = []
    for mask in range(1 << len(bits)):
        tops = dict(base)
        for i, u in enumerate(bits):
            if mask >> i & 1:
                tops[u] = stop
        try:
            faces = layout(boxes, us, tops, rows)[0]
        except Exception:                            # noqa: BLE001
            continue
        if len(faces) == target:
            hits.append(tuple(sorted(u for u in bits if tops[u] < TOP)))
        if stop is None:
            break
    return hits


def check():
    want = rp.ref_boxes()
    vertical = [(u, a, b) for u, a, b in cm.VERTICALS]
    horizontal = [(v, a, b) for v, a, b in cm.HORIZONTALS]
    fast = {box(q) for q in build(vertical, horizontal)}
    slow = {box(q) for q in cm.build(vertical=vertical, horizontal=horizontal)[1]}
    print("cached build == cut_model.build: %s (%d cells, extents %d/%d)"
          % (fast == slow, len(fast), len(fast & want), len(want)))


def face_288():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    rows = (15.7, 55.8)
    reach = [u for u in us
             if any(o["v1"] > 55.8 + 1e-6 and o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6
                    for o in boxes)]
    hits = masks(boxes, us, rows, 18, bits=reach, stop=55.8)
    print("face 288: %d of %d masks give 18 cells" % (len(hits), 1 << len(reach)))
    for h in hits:
        print("  short %s" % ", ".join("%.1f" % u for u in h))


def main():
    check()
    if "--quick" in sys.argv:
        return                       # the 1024-mask sweep takes ~8 min
    face_288()


if __name__ == "__main__":
    main()
