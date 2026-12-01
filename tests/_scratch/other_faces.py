"""The same rules on faces 42 and 155: neither of them is 288.

Everything measured so far was measured on face 288 (425 x 73.5, 24 openings,
18 cells).  A rule that only fits one face is a curve fit.  The part has two
more paving faces whose reference sits in the same export, and neither has ever
been looked at:

    face 42   261.5 x 67.6, 46 openings  -> 30 cells
    face 155  407 x 75.0,  14 openings   -> 14 cells

(The raw polygon counts on those two levels are 32 and 20: `z = 2.5` also holds
two boss tops of 6 mm2 each and `z = 15` three pairs of 11.5 mm2 strips, and
counting those as cells is what made them look like 32 and 20 at first.)

The rules being tested are the three that were *derived* on 288 and cost no free
parameter:

    1. a row sits on the mid of an opening band,
    2. a vertical sits on the mid of an opening's u edges,
    3. every opening is crossed by some line, and the ones no vertical crosses
       are the ones a row closes.

Then, with the verticals and the rows the reference itself uses, the four phases
have to give back its cell count -- that is the part that says the phases are
not a description of 288 either.

The export frame is the model frame with y and z swapped and y mirrored
(`obj = (x, z + 289.84, 69.24 - y)`), so a face plane is one level along the
obj's y axis.  Whether a face's u and v come out mirrored is then not a guess:
it is the sign of the face's own axes in that frame -- `u` follows `x`, and `v`
follows `-y`.  All three faces below confirm it (the openings end up inside the
cells' holes, not on their material).

    python tests/_scratch/other_faces.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from forgebridge import paving  # noqa: E402
from ring_match import plane_rings, simplify  # noqa: E402

OBJ = "D:/moi_capture/batch_rerun/04_后面板.obj"
Y0 = 289.843881                      # model z 0 sits here in the export
FACES = ((288, 0.0, 18), (42, 2.5, 30), (155, 15.0, 14))
TOL = 0.06


def axes(index):
    """The face's own u and v axes, straight from its plane."""
    from OCP.STEPControl import STEPControl_Reader
    from forgebridge import cad_cells as cc
    reader = STEPControl_Reader()
    reader.ReadFile("D:/moi_capture/p04.stp")
    reader.TransferRoots()
    entries, _ = cc._faces(reader.OneShape(), tolerant=True)
    u, v, _ = cc._paving_axes(entries[index][0])
    return float(u[0]), float(v[1])


def _in_ring(ring, p):
    x, y = float(p[0]), float(p[1])
    inside = False
    n = len(ring)
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        if (a[1] > y) != (b[1] > y):
            if x < a[0] + (y - a[1]) * (b[0] - a[0]) / (b[1] - a[1]):
                inside = not inside
    return inside


def keep_largest(cells):
    """Keep the cells of one face: the largest set joined by shared edges.

    A level can hold a dozen faces (z = 2.5 holds twenty-three: the big one plus
    every boss and pocket floor), and reading them all together mixes the answer
    with the neighbours'.  A centroid test is not enough -- the centroid of a
    cell that wraps a hole lands in the hole -- but the cells of one face are
    exactly the ones connected to each other by shared edges, and the paving face
    is always the biggest such group.
    """
    if not cells:
        return cells
    parent = list(range(len(cells)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def key(p, q):
        a = (round(float(p[0]), 2), round(float(p[1]), 2))
        b = (round(float(q[0]), 2), round(float(q[1]), 2))
        return (a, b) if a <= b else (b, a)

    seen = {}
    for i, q in enumerate(cells):
        n = len(q)
        for k in range(n):
            e = key(q[k], q[(k + 1) % n])
            if e in seen:
                parent[find(i)] = find(seen[e])
            else:
                seen[e] = i
    groups = {}
    for i in range(len(cells)):
        groups.setdefault(find(i), []).append(i)
    best = max(groups.values(),
               key=lambda g: sum(abs(paving._area(cells[i])) for i in g))
    return [cells[i] for i in best]


def ref_cells(level, region=None):
    """Cells on the plane -- and only the ones on *this* face.

    A level can hold a dozen faces (z = 2.5 holds twenty-three: the big one plus
    every boss and pocket floor), and reading them all together mixes the answer
    with the neighbours'.  A cell belongs to the face when it lies in the face's
    own material: inside the outer ring and outside every hole.
    """
    out = []
    for r in plane_rings(OBJ, 1.0, Y0 + level, 1):
        out.append(simplify(r))
    return out


def to_uv(cells, region, su, sv):
    """Export (x, z) -> the face's own uv, by its outer box."""
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    pts = np.vstack(cells)
    for axis, sign in ((0, su), (1, sv)):
        lo_r, hi_r = float(pts[:, axis].min()), float(pts[:, axis].max())
        lo_f, hi_f = float(outer[:, axis].min()), float(outer[:, axis].max())
        if abs((hi_r - lo_r) - (hi_f - lo_f)) > 0.3:
            raise SystemExit("axis %d: span %.2f vs %.2f"
                             % (axis, hi_r - lo_r, hi_f - lo_f))
        base = lo_f if sign > 0 else hi_f
        for q in cells:
            q[:, axis] = (q[:, axis] - lo_r) * sign + base
    return cells


def clusters(values, tol=TOL):
    out = []
    for v in sorted(values):
        if out and v - out[-1][-1] < tol:
            out[-1].append(v)
        else:
            out.append([v])
    return [float(np.mean(g)) for g in out]


def _dist_to(ring, p):
    a = ring
    b = np.roll(ring, -1, axis=0)
    ab = b - a
    den = np.einsum("ij,ij->i", ab, ab)
    den[den < 1e-12] = 1e-12
    t = np.clip(np.einsum("ij,ij->i", p - a, ab) / den, 0.0, 1.0)
    q = a + t[:, None] * ab
    return float(np.min(np.hypot(*(q - p).T)))


def cut_lines(cells, region, tol=0.06, least=0.10):
    """The lines where two cells meet, and how far each runs.

    Two cheaper tests both fail.  Matching edges by their endpoints under-reports,
    because a shared run is usually split differently on the two sides
    (T-junctions).  Asking whether an edge's midpoint sits on a ring over-reports,
    because a ring here is a sampled arc and the export's chord is up to a few
    hundredths off it -- and the openings of face 42 are rounded, so every hole
    edge came back as a cut.

    What is actually true is that a cut is where *two* cells both have an edge on
    the same line and those edges overlap.  A hole edge has only one cell behind
    it.  This counts overlap, which is what the T-junctions were hiding.
    """
    groups = {}

    def put(axis, pos, lo, hi, owner):
        for key in list(groups):
            if key[0] == axis and abs(key[1] - pos) < tol:
                groups[key].append((lo, hi, owner))
                return
        groups[(axis, pos)] = [(lo, hi, owner)]

    for i, q in enumerate(cells):
        n = len(q)
        for k in range(n):
            a, b = q[k], q[(k + 1) % n]
            if abs(a[0] - b[0]) < 0.05:
                put("V", 0.5 * (a[0] + b[0]), min(a[1], b[1]), max(a[1], b[1]), i)
            elif abs(a[1] - b[1]) < 0.05:
                put("H", 0.5 * (a[1] + b[1]), min(a[0], b[0]), max(a[0], b[0]), i)

    out = []
    for (axis, pos), edges in groups.items():
        spans = []
        for i in range(len(edges)):
            for j in range(i + 1, len(edges)):
                a0, a1, oa = edges[i]
                b0, b1, ob = edges[j]
                if oa == ob:
                    continue
                lo, hi = max(a0, b0), min(a1, b1)
                if hi - lo > 0.02:
                    spans.append((lo, hi))
        if not spans:
            continue
        spans.sort()
        merged = [list(spans[0])]
        for lo, hi in spans[1:]:
            if lo <= merged[-1][1] + 0.02:
                merged[-1][1] = max(merged[-1][1], hi)
            else:
                merged.append([lo, hi])
        if sum(b - a for a, b in merged) < least:
            continue
        out.append((axis, float(pos), merged))
    return out


def report(index, level, want_cells):
    region = ar.load(index)
    ux, vy = axes(index)
    cells = keep_largest(
        to_uv(ref_cells(level), region,
              1.0 if ux > 0 else -1.0, 1.0 if vy < 0 else -1.0))
    lines = cut_lines(cells, region)
    vert = [(p, sp) for a, p, sp in lines if a == "V"]
    horz = [(p, sp) for a, p, sp in lines if a == "H"]
    boxes = paving.openings(region)
    outer = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
    v_hi = float(outer[:, 1].max())

    cols = clusters([v[0] for v in vert])
    rows_ = clusters([h[0] for h in horz])
    bands = clusters([0.5 * (b["v0"] + b["v1"]) for b in boxes])
    mids = clusters([0.5 * (b["u0"] + b["u1"]) for b in boxes])

    print("== face %d  openings %d  cells %d (want %d)"
          % (index, len(boxes), len(cells), want_cells))
    print("   rows %s" % " ".join("%.2f" % v for v in rows_))
    print("   cols %s" % " ".join("%.2f" % v for v in cols))
    hits = [v for v in rows_ if min(abs(v - m) for m in bands) < TOL]
    print("   1 row on a band mid  : %d / %d   miss %s"
          % (len(hits), len(rows_),
             [round(v, 2) for v in rows_ if v not in hits] or "-"))
    hits = [v for v in cols if min(abs(v - m) for m in mids) < TOL]
    print("   2 col on an edge mid : %d / %d   miss %s"
          % (len(hits), len(cols),
             [round(v, 2) for v in cols if v not in hits] or "-"))

    whole = [(round(b["u0"], 1), round(b["u1"], 1), round(b["v0"], 1), round(b["v1"], 1))
             for b in boxes
             if not any(c > b["u0"] + TOL and c < b["u1"] - TOL for c in cols)
             and not any(r > b["v0"] + TOL and r < b["v1"] - TOL for r in rows_)]
    print("   3 openings left whole: %d  %s" % (len(whole), whole[:3]))

    top = {}
    for pos, spans in vert:
        for c in cols:
            if abs(c - pos) < TOL:
                top[c] = max(top.get(c, -1e9), spans[0][1] if len(spans) == 1
                             else max(h for _, h in spans))
    wait = [c for c in cols if top.get(c, -1e9) < v_hi - TOL]
    print("   wait (from extents)  : %s" % " ".join("%.2f" % v for v in sorted(wait)))

    got = paving.decompose(region, cols, rows_, wait=wait)
    print("   phases -> %d cells (want %d)" % (len(got), want_cells))
    mine = set(paving.boxes(got))
    theirs = set(paving.boxes([[{"pts": q}] for q in cells]))
    print("   boxes equal %d / %d, extra %d"
          % (len(mine & theirs), len(theirs), len(mine - theirs)))
    if mine - theirs:
        print("   extra %s" % sorted(mine - theirs)[:4])
    if theirs - mine:
        print("   missing %s" % sorted(theirs - mine)[:4])
    return region, cols, rows_, wait, boxes


def main():
    for index, level, want in FACES:
        report(index, level, want)
        print()


if __name__ == "__main__":
    main()
