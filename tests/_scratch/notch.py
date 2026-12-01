"""What a cell is allowed to look like.

The cut set is settled except for one input -- which verticals stop -- and the
cell count alone cannot pick it (306 of 1024 stop-sets give 18 cells, section
48.3).  So the judge has to be a property of the *cells*, not of the counts.

The obvious candidate is how many separate hole remnants a cell carries.  Every
cell here is a rectangle with bites taken out of its edges: a hole that a cut
passes through leaves one remnant on each side, and a cell that ends up with two
unrelated remnants on its boundary is a cell MoI would have cut again.  This file
measures that number for the reference and for the near misses, so the rule -- if
there is one -- is read off the numbers instead of guessed.

A remnant is a maximal run of boundary edges that lie on one original hole.

    ./runtime/python.exe tests/_scratch/notch.py
    ./runtime/python.exe tests/_scratch/notch.py --all     every stop-set, counted
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import extents as ex  # noqa: E402
import line_class as lc  # noqa: E402


def edge_key(a, b):
    a = (round(float(a[0]), 4), round(float(a[1]), 4))
    b = (round(float(b[0]), 4), round(float(b[1]), 4))
    return (a, b) if a <= b else (b, a)


def hole_edges(index=288):
    """Every original hole edge, tagged with the hole it belongs to."""
    _, (outer, holes, _frame) = ex.loops(index)
    owner = {}
    for i, h in enumerate(holes):
        pts = h[:, :2] if h.shape[1] > 2 else h
        for p, q in zip(pts, pts[1:]):
            owner[edge_key(p, q)] = i
    return owner


def remnants(face, owner):
    """Maximal runs of face-boundary edges on one hole, as a list of hole ids."""
    pts = face[:, :2] if face.shape[1] > 2 else face
    tags = [owner.get(edge_key(p, q)) for p, q in zip(pts, pts[1:])]
    if not any(t is not None for t in tags):
        return []
    runs = []
    n = len(tags)
    start = tags.index(next(t for t in tags if t is not None))
    for i in range(n):
        t = tags[(start + i) % n]
        if t is not None and (not runs or runs[-1] != t):
            runs.append(t)
    # a run that wraps the seam of the array still counts once
    if len(runs) > 1 and runs[0] == runs[-1]:
        runs.pop()
    return runs


def report(tag, boxes, us, tops, rows, owner):
    faces = ex.layout(boxes, us, tops, rows)[0]
    counts = [len(remnants(f, owner)) for f in faces]
    hist = {}
    for c in counts:
        hist[c] = hist.get(c, 0) + 1
    print("  %-24s %2d cells  remnants/cell %s  max %d"
          % (tag, len(faces), " ".join("%d:%d" % kv for kv in sorted(hist.items())),
             max(counts)))
    return hist, faces, counts


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    us = [u for u, _, _ in cm.VERTICALS]
    rows = (15.7, 55.8)
    owner = hole_edges(288)

    stop = {194.5, 304.5}
    full = dict.fromkeys(us, 75.0)
    ref = dict(full)
    for u in stop:
        ref[u] = 55.8

    print("face 288, holes tagged: %d edges over %d holes" % (len(owner), len(set(owner.values()))))
    report("reference", boxes, us, ref, rows, owner)
    report("no stop at all", boxes, us, full, rows, owner)
    for extra in ((194.5,), (304.5,), (278.0,), (222.0,)):
        t = dict(full)
        for u in extra:
            t[u] = 55.8
        report("short %s" % ",".join("%.1f" % u for u in extra), boxes, us, t, rows, owner)

    if "--all" not in sys.argv:
        return

    print("\n  every stop-set with 18 cells, by its worst cell:")
    hist18 = {}
    odd = []
    for mask in range(1 << 10):
        bits = [u for u in us if u not in ()]
        reach = [u for u in us
                 if any(o["v1"] > 55.8 + 1e-6 and o["u0"] - 1e-6 <= u <= o["u1"] + 1e-6
                        for o in boxes)]
        t = dict(full)
        for i, u in enumerate(reach):
            if mask >> i & 1:
                t[u] = 55.8
        try:
            faces = ex.layout(boxes, us, t, rows)[0]
        except Exception:                             # noqa: BLE001
            continue
        if len(faces) != 18:
            continue
        counts = [len(remnants(f, owner)) for f in faces]
        key = max(counts)
        hist18[key] = hist18.get(key, 0) + 1
        if key <= 1:
            odd.append(tuple(sorted(u for u in reach if t[u] < 75.0)))
    print("  18-cell stop-sets by max remnants in one cell: %s"
          % " ".join("%d:%d" % kv for kv in sorted(hist18.items())))
    print("  those whose worst cell has <=1 remnant: %d" % len(odd))
    for s in odd[:10]:
        print("    short %s" % (", ".join("%.1f" % u for u in s) or "none"))


if __name__ == "__main__":
    main()
