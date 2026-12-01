"""One cut per opening: retire the opening, not just the edge.

The policy_search machines cut face 288 into 25-29 cells because an opening has
four edges and each keeps offering its own midline after the first one is used.
MoI retires the whole opening (section 32.2), so a second cut through the same
hole is impossible.

This adds that single law to the same recursion and nothing else, then asks two
questions:

  * how many cells are left?  (the reference is 18, the no-retire machines 25-29)
  * does the tie key still matter once the openings are retired?

    ./runtime/python.exe tests/_scratch/hole_retire.py
"""
import itertools
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar          # noqa: E402
import primal_recursion as pr       # noqa: E402
import replay as rp                 # noqa: E402
from policy_search import key_for, region_288  # noqa: E402

EPS = 1e-9


def is_hole(ring):
    """Openings run clockwise in the face's frame, the outer wire does not."""
    return pr.area(ring["pts"]) < 0


def centre(ring):
    return ring["pts"].mean(axis=0)


def bbox(ring):
    p = ring["pts"]
    return (float(p[:, 0].min()), float(p[:, 0].max()),
            float(p[:, 1].min()), float(p[:, 1].max()))


def retired(ring, dead):
    """A fragment of a retired opening: its centre lies inside the retired box."""
    c = centre(ring)
    for x0, x1, y0, y1 in dead:
        if x0 - 1e-6 <= c[0] <= x1 + 1e-6 and y0 - 1e-6 <= c[1] <= y1 + 1e-6:
            return True
    return False


def crossed(ring, m, d):
    s = (ring["pts"] - m) @ d
    return float(s.min()) < -EPS and float(s.max()) > EPS


def pair_rows(ring, ri):
    """The vertex-pair midline of one opening, in arc_recursion's row shape.

    `primal_recursion.candidates(pairs=True)` has this branch but its score has no
    CLOSED_COST term, so the reference's first cut (V56, the arc's own midpoint)
    never appears there.  `arc_recursion.candidates` has the closed term but no
    vertex pair.  This borrows the pair branch and keeps the other machine's score
    shape, so the two candidates sit in one list.
    """
    pts = ring["pts"]
    n = len(pts)
    spans = [float(np.hypot(*(pts[(i + 1) % n] - pts[i]))) for i in range(n)]
    turns = [pr.turn_at(pts[i - 1], pts[i], pts[(i + 1) % n]) for i in range(n)]
    out = []
    for vertical in (True, False):
        vary, same = (1, 0) if vertical else (0, 1)
        lo = int(np.argmin(pts[:, vary]))
        hi = int(np.argmax(pts[:, vary]))
        if abs(float(pts[lo][same] - pts[hi][same])) > 0.5:
            continue
        length = float(abs(pts[lo][vary] - pts[hi][vary]))
        if length < 0.2:
            continue
        cost = 0.0
        for k in (lo, hi):
            cost += ((spans[k - 1] + length + spans[(k + 1) % n]) / 3.0 * ar.SCALE
                     + pr.pen(turns[k]))
        cost *= 0.5
        m = 0.5 * (pts[lo] + pts[hi])
        d = np.array([0.0, 1.0]) if vertical else np.array([1.0, 0.0])
        out.append((cost, ri, lo, hi,
                    {"mid": m, "nrm": d, "len": length, "line": False}, length))
    return out


def build_owner(region):
    """Which opening each primal edge came from, keyed by the edge object itself.

    A ring's vertex count and centre both change when it is split, but `org[i]`
    keeps pointing at the very STEP edge it came from, so id() survives every
    cut.  That is what makes the file order usable as a tie key.
    """
    own = {}
    for idx, ring in enumerate(region):
        if not is_hole(ring):
            continue
        for o in ring["org"]:
            if o is not None:
                own.setdefault(id(o), idx)
    return own


def build_seq(region):
    """The order the edges sit in the face, straight out of the STEP file."""
    seq, n = {}, 0
    for ring in region:
        for o in ring["org"]:
            if o is not None and id(o) not in seq:
                seq[id(o)] = n
                n += 1
    return seq


def edge_seq(e, seq):
    o = e.get("org")
    if o is None:
        return 10 ** 7
    return seq.get(id(o), 10 ** 7)


def ring_hid(ring, owner):
    for o in ring["org"]:
        if o is not None:
            h = owner.get(id(o))
            if h is not None:
                return h
    return None


def run(region, tie="file", push="lr", limit=400, retire=True, pairs=False):
    owner = build_owner(region)
    seq = build_seq(region)
    dead, stack, cells, cuts = set(), [region], [], 0
    trace = []
    while stack:
        face = stack.pop()
        rows = []
        cand = ar.candidates(face) if len(face) > 1 else []
        if pairs and cand:
            for ri, ring in enumerate(face):
                if is_hole(ring):
                    cand = cand + pair_rows(ring, ri)
        for r in cand:
            ring = face[r[1]]
            if not is_hole(ring):
                hid = -1
            else:
                hid = ring_hid(ring, owner)
                if retire and hid in dead:
                    continue
                if hid is None:
                    hid = -1
            sign = -1 if tie.endswith("-rev") else 1
            key = (round(r[0], 6), sign * (hid if hid >= 0 else 10 ** 6), r[2])
            if tie in ("ring", "ring-rev", "pos", "u", "u-rev"):
                key = key_for(r, tie)
            elif tie in ("seq", "seq-rev"):
                o = ring["org"][r[2]] if r[2] < len(ring["org"]) else None
                n = seq.get(id(o), 10 ** 7) if o is not None else 10 ** 7
                key = (n, r[2]) if tie == "seq" else (-n, r[2])
            elif tie == "free":
                key = (0, 0)
            rows.append((key, r, hid))
        if not rows or cuts >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda x: x[0])
        cost, ri, i, j, e, span = rows[0][1]
        m = np.asarray(e["mid"], dtype=float)
        d = np.asarray(e["nrm"], dtype=float)
        d = d / max(float(np.hypot(*d)), 1e-12)
        fresh = set()
        if retire:
            for r in face:
                if is_hole(r) and crossed(r, m, d):
                    h = ring_hid(r, owner)
                    if h is not None:
                        fresh.add(h)
        left, right = pr.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        dead |= fresh
        cuts += 1
        trace.append((float(m[0]), float(m[1]), bool(e["line"]), e["len"],
                      ri, i, len(fresh)))
        if push == "lr":
            stack.extend([left, right])
        else:
            stack.extend([right, left])
    return cells, trace, dead


def main():
    region = region_288()
    ref = rp.ref_boxes()
    print("face 288: reference %d cells" % len(ref))
    print("%-9s %-4s %5s %6s %6s  %s"
          % ("tie", "push", "cuts", "cells", "boxes", "note"))
    best = None
    for tie, push, pairs in itertools.product(
            ("file", "file-rev", "seq", "seq-rev"),
            ("lr",),
            (True, False)):
        cells, trace, dead = run(region, tie, push, retire=True, pairs=pairs)
        ours = {rp.box(c) for c in cells}
        hit = len(ours & ref)
        note = "pairs" if pairs else "edges only"
        if len(cells) == 18 and ours == ref:
            note += "  EXACT"
        elif len(cells) == 18:
            note += "  %d/18 boxes" % hit
        print("%-9s %-4s %5d %6d %6d  %s"
              % (tie, push, len(trace), len(cells), hit, note))
        sys.stdout.flush()
        row = (hit, len(cells), tie, push, trace)
        if best is None or (row[0], -abs(row[1] - 18)) > \
                (best[0], -abs(best[1] - 18)):
            best = row
    if best:
        hit, ncell, tie, push, trace = best
        print("\nbest: tie=%s push=%s  %d cells  %d/18 boxes" % (tie, push, ncell, hit))
        print("cut order:")
        for n, (u, v, line, ln, ri, i, fresh) in enumerate(trace, 1):
            print("  %2d  %s (%7.2f,%6.2f) len %6.2f ring %2d edge %d  retires %d"
                  % (n, "V" if abs(np.cos(np.pi / 2)) < 2 else ("L" if line else "A"),
                     u, v, ln, ri, i, fresh))


if __name__ == "__main__":
    main()
