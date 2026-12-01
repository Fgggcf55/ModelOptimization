"""Which verticals span the whole plate, read straight out of MoI's OBJ.

A vertical that is cut before the top row stops at the row; one that waits for
the row is cut through it and spans the plate edge to edge.  So "did this
vertical wait" is observable in the export without any model of ours -- take
each cell box, read the vertical edges it contributes, union the v-intervals
per u, and ask whether the union reaches both plate edges.

    python tests/_scratch/vcover.py <obj> [<obj> ...]
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

from oracle_mirror import cells  # noqa: E402

TOL = 0.4


def spans(path, level=None):
    return spans_of(cells(path, level))


def spans_of(boxes):
    """Same reading, but from a box list -- so our own cells can be scored too."""
    if not boxes:
        return [], []
    v0 = min(b[2] for b in boxes)
    v1 = max(b[3] for b in boxes)
    u0 = min(b[0] for b in boxes)
    u1 = max(b[1] for b in boxes)
    cols, rows = {}, {}
    for a, b, c, d in boxes:
        for x in (a, b):
            cols.setdefault(round(x, 1), []).append((c, d))
        for y in (c, d):
            rows.setdefault(round(y, 1), []).append((a, b))
    out_v = []
    for x in sorted(cols):
        if x <= u0 + TOL or x >= u1 - TOL:
            continue
        iv = merged(cols[x])
        out_v.append((x, iv, abs(iv[0][0] - v0) < TOL and abs(iv[-1][1] - v1) < TOL))
    out_h = []
    for y in sorted(rows):
        if y <= v0 + TOL or y >= v1 - TOL:
            continue
        iv = merged(rows[y])
        out_h.append((y, iv))
    return out_v, out_h


def merged(intervals):
    iv = sorted(intervals)
    out = [list(iv[0])]
    for a, b in iv[1:]:
        if a <= out[-1][1] + TOL:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return [(a, b) for a, b in out]


def report(path, level=None):
    vs, hs = spans(path, level)
    print("%s  %d verticals, %d rows" % (path, len(vs), len(hs)))
    for x, iv, full in vs:
        print("   u %7.1f  v %s  %s" % (x, " ".join("%.1f-%.1f" % t for t in iv),
                                        "FULL" if full else ""))
    for y, iv in hs:
        print("   v %7.1f  u %s" % (y, " ".join("%.1f-%.1f" % t for t in iv)))
    return vs, hs


if __name__ == "__main__":
    for p in sys.argv[1:]:
        report(p)
        print()
