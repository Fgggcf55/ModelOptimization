"""Is the reference taking, at every step, the last-written hole of the cheapest tier?

probe: the face after V56 has three candidates at cost 2999.54 -- V194.0 from
hole 3, V166.0 from hole 4, V110.0 from hole 6 -- and the reference takes 110,
the largest hole index of the three.  If that holds for all fourteen cuts, the
rule is "cheapest tier, last hole wins", and the tier is a real number the
disassembly already gives us.

    ./runtime/python.exe tests/_scratch/tier_walk.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar          # noqa: E402
import hole_retire as hr            # noqa: E402
import primal_recursion as pr       # noqa: E402
import replay as rp                 # noqa: E402


def line_of(e):
    d = np.asarray(e["nrm"], dtype=float)
    d = d / max(float(np.hypot(*d)), 1e-12)
    m = np.asarray(e["mid"], dtype=float)
    if abs(d[0]) < 1e-6:
        return "V", float(m[0])
    if abs(d[1]) < 1e-6:
        return "H", float(m[1])
    return "?", float("nan")


def pool(face, owner, dead, pairs=True):
    cand = ar.candidates(face)
    if pairs:
        for ri, ring in enumerate(face):
            if hr.is_hole(ring):
                cand = cand + hr.pair_rows(ring, ri)
    rows = []
    for r in cand:
        a, p = line_of(r[4])
        if a == "?":
            continue
        ring = face[r[1]]
        hid = hr.ring_hid(ring, owner) if hr.is_hole(ring) else -1
        if hid in dead:
            continue
        rows.append((round(r[0], 6), hid if hid is not None else -1, a, p, r))
    rows.sort(key=lambda q: (q[0], q[1]))
    return rows


def main():
    region = hr.region_288()
    owner = hr.build_owner(region)
    dead = set()
    regions = [region]
    print("%-4s %-5s %7s %10s %5s %6s %6s  %s"
          % ("cut", "line", "at", "cost", "hid", "tier", "of", "tier members (hid@at)"))
    ok = bad = 0
    for step, (pos, axis) in enumerate(rp.REF_ORDER, 1):
        face, target = None, None
        for reg in regions:
            if len(reg) <= 1:
                continue
            m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
            d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
            left, right = pr.split_region(reg, m, d)
            if left and right:
                face, target = reg, (m, d)
                break
        if face is None:
            print("%-4d %-5s %7.1f   crosses nothing" % (step, axis, pos))
            continue
        rows = pool(face, owner, dead)
        hit = [q for q in rows if q[2] == axis and abs(q[3] - pos) < 0.3]
        if not hit:
            print("%-4d %-5s %7.1f   not a candidate" % (step, axis, pos))
            continue
        cost, hid, _, _, _ = hit[0]
        tier = [q for q in rows if abs(q[0] - cost) < 1e-6]
        best_hid = max(q[1] for q in tier)
        good = abs(hid - best_hid) < 1e-9
        ok += good
        bad += (not good)
        members = ", ".join("%d@%.1f" % (q[1], q[3]) for q in tier[:7])
        print("%-4d %-5s %7.1f %10.2f %5d %6s %6d  %s%s"
              % (step, axis, pos, cost, hid, "MAX" if good else "-", len(tier),
                 members, "" if good else "   <-- misses"))
        m, d = target
        for ring in face:
            if hr.is_hole(ring) and hr.crossed(ring, m, d):
                h = hr.ring_hid(ring, owner)
                if h is not None:
                    dead.add(h)
        left, right = pr.split_region(face, m, d)
        regions = [g for g in regions if g is not face] + [left, right]
    print("\nlast hole of the cheapest tier: %d of %d cuts" % (ok, ok + bad))
    print("cells after the reference order: %d" % len([g for g in regions if g]))


if __name__ == "__main__":
    main()
