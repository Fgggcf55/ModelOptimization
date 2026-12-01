"""What the second cut was actually choosing between.

hole_retire lands 17 cuts / 18 cells but the boxes miss 15 of 18, and the second
cut is V324.5 where the reference has V110.  Either the score of 324.5 is below
110, or the two tie and the key is wrong.  This prints the top of the candidate
table of the face the second cut lands in, so the answer is a number rather than
a guess.

    ./runtime/python.exe tests/_scratch/probe_cands.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar          # noqa: E402
import hole_retire as hr            # noqa: E402
import primal_recursion as pr       # noqa: E402


def line_of(e):
    d = np.asarray(e["nrm"], dtype=float)
    d = d / max(float(np.hypot(*d)), 1e-12)
    m = np.asarray(e["mid"], dtype=float)
    if abs(d[0]) < 1e-6:
        return "V", float(m[0]), float(m[1])
    if abs(d[1]) < 1e-6:
        return "H", float(m[1]), float(m[0])
    return "?", float(m[0]), float(m[1])


def table(face, owner, dead, n=14):
    rows = []
    for r in ar.candidates(face):
        ring = face[r[1]]
        hid = hr.ring_hid(ring, owner) if hr.is_hole(ring) else -1
        if hid in dead:
            continue
        a, pos, other = line_of(r[4])
        rows.append((r[0], hid if hid is not None else -1, a, pos, other, r[4]["len"]))
    rows.sort(key=lambda q: (round(q[0], 6), q[1]))
    print("  %-3s %8s %4s %9s %8s %7s" % ("#", "cost", "hid", "line", "at", "len"))
    for k, (cost, hid, a, pos, other, ln) in enumerate(rows[:n], 1):
        print("  %-3d %8.2f %4d %9s %8.2f %7.2f" % (k, cost, hid, a, pos, ln))
    return rows


def main():
    ar.CACHE_COST = False
    ar.INT_COST = False
    ar.COST_MODE = "ring"
    region = ar.load(288)
    owner = hr.build_owner(region)
    print("face 288, %d rings" % len(region))

    rows = table(region, owner, set())
    print("\nthe reference's first cut is V56; the table's first is %s %.2f"
          % (rows[0][2], rows[0][3]))

    cost, hid, a, pos, other, ln = rows[0]
    m = np.array([pos, 0.0]) if a == "V" else np.array([0.0, pos])
    d = np.array([0.0, 1.0]) if a == "V" else np.array([1.0, 0.0])
    dead = set()
    for ring in region:
        if hr.is_hole(ring) and hr.crossed(ring, m, d):
            h = hr.ring_hid(ring, owner)
            if h is not None:
                dead.add(h)
    left, right = pr.split_region(region, m, d)
    print("\nafter %s %.2f: %d + %d rings, %d openings retired"
          % (a, pos, len(left), len(right), len(dead)))
    for name, face in (("left", left), ("right", right)):
        if not face:
            continue
        print("\n  --- %s piece (%d rings) ---" % (name, len(face)))
        table(face, owner, dead, n=12)


if __name__ == "__main__":
    main()
