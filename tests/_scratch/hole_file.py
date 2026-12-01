"""One cut per opening, on the file's own edge numbers, with the vertex-pair branch.

Three things that were each known separately and never put together:

  * `primal_recursion.candidates(pairs=True)` offers the vertex-pair midline of a
    stadium opening -- that is where u=110 and u=222 come from, and the edge-midpoint
    machine (`arc_recursion.candidates`) cannot produce them at all.
  * `org[i][4]` is the STEP edge's own number and survives every split, so it is a
    tie key that does not move when the face is re-cut.
  * an opening retires once a cut crosses it (section 32.2), which is what pins the
    cut count at 17.

`hole_retire.py` had the third and the wrong candidate pool.  This has all three.

    ./runtime/python.exe tests/_scratch/hole_file.py
"""
import itertools
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import primal_recursion as pr       # noqa: E402
import replay as rp                 # noqa: E402

EPS = 1e-9


def is_hole(ring):
    return pr.area(ring["pts"]) < 0


def owner_of(region):
    """opening index for every STEP edge number that belongs to one."""
    own = {}
    for idx, ring in enumerate(region):
        if not is_hole(ring):
            continue
        for o in ring["org"]:
            if o is not None:
                own.setdefault(o[4], idx)
    return own


def ring_hid(ring, own):
    for o in ring["org"]:
        if o is not None:
            h = own.get(o[4])
            if h is not None:
                return h
    return None


def crossed(ring, m, d):
    s = (ring["pts"] - m) @ d
    return float(s.min()) < -EPS and float(s.max()) > EPS


def run(region, own, order="file", pairs=True, retire=True, limit=400):
    dead, stack, cells, cuts = set(), [region], [], []
    while stack:
        face = stack.pop()
        rows = []
        for r in (pr.candidates(face, pairs=pairs, order="file") if len(face) > 1 else []):
            cost, ri, fid, d, m, length, kind = r
            ring = face[ri]
            hid = ring_hid(ring, own) if is_hole(ring) else None
            if retire and hid in dead:
                continue
            key = fid if order == "file" else -fid
            rows.append((round(cost, 6), key, ri, hid, r))
        if not rows or len(cuts) >= limit:
            cells.append(face)
            continue
        rows.sort(key=lambda q: (q[0], q[1], q[2]))
        cost, key, ri, hid, r = rows[0]
        _, _, fid, d, m, length, kind = r
        m = np.asarray(m, dtype=float)
        d = np.asarray(d, dtype=float)
        fresh = set()
        if retire:
            for ring in face:
                if is_hole(ring) and crossed(ring, m, d):
                    h = ring_hid(ring, own)
                    if h is not None:
                        fresh.add(h)
        left, right = pr.split_region(face, m, d)
        if not left or not right:
            cells.append(face)
            continue
        dead |= fresh
        cuts.append((m, d, length, cost, kind, fid, len(fresh)))
        stack.extend([left, right])
    return cells, cuts


def main():
    region = pr.load(288)
    ref = rp.ref_boxes()
    print("face 288: %d rings, reference %d cells" % (len(region), len(ref)))
    print("%-9s %-7s %5s %6s %6s  %s"
          % ("order", "pairs", "cuts", "cells", "boxes", "note"))
    best = None
    for order, pairs in itertools.product(("file", "file-rev"), (True, False)):
        own = owner_of(region)
        cells, cuts = run(region, own, order=order, pairs=pairs)
        ours = {rp.box(c) for c in cells}
        hit = len(ours & ref)
        note = ""
        if len(cells) == 18 and ours == ref:
            note = "EXACT"
        elif len(cells) == 18:
            note = "%d/18 boxes" % hit
        print("%-9s %-7s %5d %6d %6d  %s"
              % (order, pairs, len(cuts), len(cells), hit, note))
        sys.stdout.flush()
        score = (hit, -abs(len(cells) - 18))
        if best is None or score > best[0]:
            best = (score, order, pairs, cells, cuts, hit)
    _, order, pairs, cells, cuts, hit = best
    print("\nbest: order=%s pairs=%s  %d cuts  %d cells  %d/18 boxes"
          % (order, pairs, len(cuts), len(cells), hit))
    print("cut order:")
    for n, (m, d, length, cost, kind, fid, fresh) in enumerate(cuts, 1):
        axis = "V" if abs(d[0]) < 1e-6 else "H"
        at = m[0] if axis == "V" else m[1]
        print("  %2d %-4s %s %7.2f  len %6.2f  cost %8.1f  edge %3s  retires %d"
              % (n, kind, axis, at, length, cost, fid, fresh))


if __name__ == "__main__":
    main()
