"""Build the cut set from the geometry: rows first, verticals after.

Everything the earlier sections established is a piece, and each piece was read
off one face or checked on one face.  This file puts them in the order the
section 46 order says they happen and runs the result -- no iteration between
spans and lengths, because iterating settles on the wrong fixed point (44.9).

    rows       section 43: every band middle that is not a wall
    positions  section 44.2: one u per class of centres
    coverage   section 44.7: a gap that holds an opening whole has to be cut by
               a row, and the gaps at a depth are bounded by the verticals that
               still exist there
    lengths    section 17.2: a vertical stops at the row it meets

The one thing that has to be decided rather than read is what "still exists"
means, and that is a fixed point: a vertical that a row swallows is not there,
and it is not there because the row swallows it.  This file therefore walks the
closure *from the row side* -- a vertical is shortened as soon as a row can cut
the opening it serves -- and reports what that does to the cell count on face
288 and on every rung of the k ladder.

    ./runtime/python.exe tests/_scratch/construct.py            face 288
    ./runtime/python.exe tests/_scratch/construct.py --ladder   all 24 rungs
"""

import json
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import cut_model as cm
import line_class as lc
import row_walk as rw
import rung_fixpoint as rf

LADDER = "D:/moi_capture/_oracle/k_ladder.json"
EPS = 1e-6
U0, U1, V0, V1 = 0.0, 425.0, 1.5, 75.0


def coverage(boxes, v, present):
    """Where a row at depth ``v`` must be cut, given the verticals there.

    A gap that holds an opening whole cannot be split by any vertical, so the row
    has to go through it; the row is cut over exactly those gaps, and touching
    gaps merge.  ``present`` are the verticals that still reach above ``v``.
    """
    xs = [U0] + [u for u in sorted(present) if U0 + EPS < u < U1 - EPS] + [U1]
    out = []
    for a, b in zip(xs, xs[1:]):
        if b - a <= EPS:
            continue
        for o in boxes:
            if o["v0"] + EPS < v < o["v1"] - EPS and \
                    a - EPS <= o["u0"] and o["u1"] <= b + EPS:
                out.append((a, b))
                break
    merged = []
    for a, b in out:
        if merged and abs(a - merged[-1][1]) <= EPS:
            merged[-1] = (merged[-1][0], b)
        else:
            merged.append((a, b))
    return merged


def close_tops(boxes, rows, us, floor, top, strict=False):
    """Shorten a vertical as soon as a row can cut what it was drawn for.

    A vertical serves the openings it passes through.  If those openings cross the
    row and the row covers the vertical's u, the vertical only has to reach the
    row -- above it the opening is already cut.

    ``strict`` asks the question of *every* opening the vertical serves above the
    row, not just one.  Without it a vertical is shortened as soon as any single
    opening is covered, which cascades: 110 serves slot 17 (cut by the lower row)
    and ring 6 (not cut by it), and the loose test strands ring 6.

    Monotone: a top only ever moves down, so the walk terminates.
    """
    tops = {u: top for u in us}
    for _ in range(len(us) + 2):
        changed = False
        for u in us:
            best = tops[u]
            for v in rows:
                if v >= best - EPS:
                    continue
                if strict:
                    above = [o for o in boxes
                             if o["u0"] + EPS < u < o["u1"] - EPS
                             and o["v1"] > v + EPS]
                    if not above:
                        continue
                else:
                    above = [o for o in boxes if o["u0"] - EPS <= u <= o["u1"] + EPS]
                    if not any(o["v0"] + EPS < v < o["v1"] - EPS for o in above):
                        continue                 # the row misses what u serves
                rest = [x for x in us if x != u and tops[x] > v + EPS]
                cov = coverage(boxes, v, rest)
                if not any(a + EPS < u < b - EPS for a, b in cov):
                    continue
                if strict and not all(any(a - EPS <= o["u0"] and o["u1"] <= b + EPS
                                          for a, b in cov) for o in above):
                    continue                     # a row cannot cut everything above
                best = v
            if best < tops[u] - EPS:
                tops[u] = best
                changed = True
        if not changed:
            break
    return tops


def cut_set(boxes, rows, us, floor=V0, top=V1, strict=False):
    tops = close_tops(boxes, rows, us, floor, top, strict=strict)
    vertical = [(u, floor, tops[u]) for u in sorted(us)]
    present = {u for u in us if tops[u] > EPS + floor}
    horizontal = []
    for v in rows:
        here = {u for u in us if tops[u] > v + EPS}
        horizontal += [(v, a, b) for a, b in coverage(boxes, v, here)]
    return vertical, horizontal, tops, present


def box(q):
    return (round(float(q[:, 0].min()), 1), round(float(q[:, 0].max()), 1),
            round(float(q[:, 1].min()), 1), round(float(q[:, 1].max()), 1))


def face_288(verbose=True):
    region = ar.load(288)
    boxes = lc.openings(region)
    rows = sorted(g["mid"] for g in rw.predict(region)["cuts"])
    cls = lc.classes(boxes)
    # One u per class.  Which member is drawn does not change the cell count
    # (44.5), so take the lowest centre and say so.
    allus = sorted(round(min(o["uc"] for o in g), 1) for g in cls)

    ref_u = sorted({u for u, _, _ in cm.VERTICALS})
    variants = [
        ("13 classes", allus),
        ("12 classes (drop {8,18})",
         [u for u in allus if abs(u - 250.0) > 3.0]),
        ("reference 12", ref_u),
    ]
    if verbose:
        print("face 288: rows at %s, %d classes"
              % (", ".join("%.1f" % v for v in rows), len(cls)))
        print("  %-24s %-5s %-5s %-28s %s"
              % ("verticals", "cells", "MoI", "", "short ones"))
    out = {}
    for tag, us in variants:
        for strict in (False, True):
            vertical, horizontal, tops, _ = cut_set(boxes, rows, us, strict=strict)
            try:
                _, faces, _ = cm.build(vertical=vertical, horizontal=horizontal)
                n = len(faces)
            except Exception as e:                   # noqa: BLE001
                faces, n = None, "err %s" % e
            short = [(u, b) for u, a, b in vertical if b < 74.9]
            hit = ""
            if faces is not None:
                want = {box(q) for q in cm.reference_cells()}
                ours = {box(q) for q in faces}
                hit = "extents %d/%d" % (len(ours & want), len(want))
            if verbose:
                print("  %-24s %-5s %-5s %-28s %s"
                      % (tag + (" strict" if strict else ""), n, 18, hit,
                         ", ".join("%.1f->%.1f" % s for s in short) or "none"))
            out[(tag, strict)] = (vertical, horizontal, faces, hit)
    return out, rows, boxes


def freedom():
    """Which extents are forced, and which are free?

    Fix the reference's twelve positions and four row segments, then move one
    vertical's top at a time and see what the cell count and the cell extents do.
    An extent that any alternative preserves is not information: the reference
    did not have to choose it there, so it cannot be derived from the geometry.
    """
    want = {box(q) for q in cm.reference_cells()}
    base_v = [tuple(x) for x in cm.VERTICALS]
    hs = [tuple(x) for x in cm.HORIZONTALS]

    def judge(vv):
        try:
            _, faces, _ = cm.build(vertical=vv, horizontal=hs)
        except Exception as e:                       # noqa: BLE001
            return None, repr(e)
        ours = {box(q) for q in faces}
        return (len(faces), len(ours & want)), None

    n0, err = judge(base_v)
    if err:
        print("  baseline failed: %s" % err)
        return
    print("\nfreedom: the reference's own positions, one extent moved at a time")
    print("  %-7s %-22s %-16s %s" % ("u", "top", "cells / extents", "verdict"))
    for i, (u, a, b) in enumerate(base_v):
        rows = []
        for top in sorted({75.0, 55.8, 15.7} - {b}):
            vv = list(base_v)
            vv[i] = (u, a, top)
            n, err = judge(vv)
            rows.append((top, n, err))
        keep = [t for t, n, _ in rows if n == n0]
        forced = not keep
        for top, n, err in rows:
            print("  %-7.1f -> %-18.1f %-16s %s"
                  % (u, top, "%s cells / %s" % (n[0], n[1]) if n else "err",
                     "" if n == n0 else "differs"))
        print("  %-7s %-18s %-16s %s" % ("", "", "",
              "forced" if forced else "free: also works at %s"
              % ", ".join("%.1f" % t for t in keep)))
        if forced:
            continue


def ladder():
    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("\nladder: MoI's own lines in, does the closure give MoI's own cell count?")
    print("  %-3s %4s %4s %-22s %s" % ("k", "MoI", "ours", "", "shortened"))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        region = rw.first_k(ar.load(288), k)
        boxes = lc.openings(region)
        rows = sorted(75.0 - v for v in e["v"] if 1e-6 < v < 73.5 - 1e-6)
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        if not rows or not us:
            continue
        vertical, horizontal, tops, _ = cut_set(boxes, rows, us)
        faces = rf.cells_of(region, vertical, horizontal)
        ok = len(faces) == e["cells"]
        hit += 1 if ok else 0
        short = [(u, b) for u, a, b in vertical if b < 74.9]
        print("  %-3d %4d %4d %-22s %s"
              % (k, e["cells"], len(faces), "" if ok else "  <-- differs",
                 ", ".join("%.1f->%.1f" % s for s in short) or "none"))
    print("\n  %d of %d rungs" % (hit, len(keys)))


def step(boxes, rows, us, tops):
    """One turn of the deferral map: which verticals the current layout confines."""
    out = dict(tops)
    for u in us:
        for v in rows:
            here = [x for x in us if tops[x] > v + EPS]
            cov = coverage(boxes, v, [x for x in here if x != u])
            if not any(a + EPS < u < b - EPS for a, b in cov):
                continue
            above = [o for o in boxes
                     if o["u0"] + EPS < u < o["u1"] - EPS and o["v1"] > v + EPS]
            if above and all(any(a - EPS <= o["u0"] and o["u1"] <= b + EPS
                                 for a, b in cov) for o in above):
                out[u] = min(out[u], v)
    return out


def fixpoints(boxes, rows, us):
    """Iterate the deferral map from many seeds and collect the distinct limits.

    A vertical is deferred at a row when the row passes over it and cuts every
    opening it serves above that row.  Which rows pass over it depends on which
    verticals are still there -- which depends on which are deferred.  So the
    deferral set is a fixed point of its own consequence, and the question worth
    asking is how many such points the rule admits and what each one is worth.
    """
    seeds = [dict.fromkeys(us, V1)]
    seeds.append(dict.fromkeys(us, rows[0]))
    for u in us:
        seed = dict.fromkeys(us, V1)
        seed[u] = rows[0]
        seeds.append(seed)
    for seed in seeds:
        tops = dict(seed)
        for _ in range(8):
            nxt = step(boxes, rows, us, tops)
            if nxt == tops:
                break
            tops = nxt
        yield tops


def report_fixpoints(boxes, rows, us):
    got = {}
    for tops in fixpoints(boxes, rows, us):
        key = tuple(sorted((u, round(t, 1)) for u, t in tops.items()))
        if key in got:
            continue
        vertical = [(u, V0, tops[u]) for u in sorted(us)]
        horizontal = []
        for v in rows:
            here = [x for x in us if tops[x] > v + EPS]
            horizontal += [(v, a, b) for a, b in coverage(boxes, v, here)]
        try:
            _, faces, _ = cm.build(vertical=vertical, horizontal=horizontal)
            n = len(faces)
        except Exception:                            # noqa: BLE001
            n = "err"
        got[key] = (n, sorted(u for u in us if tops[u] < V1 - EPS),
                    tuple((round(v, 1), round(a, 1), round(b, 1))
                          for v, a, b in horizontal))
    print("\nfixed points of the deferral rule (face 288, %d verticals)" % len(us))
    print("  %-5s %-34s %s" % ("cells", "deferred", "row segments"))
    for key, (n, defer, hs) in sorted(got.items(), key=lambda kv: -(kv[1][0] if
                                                                   isinstance(kv[1][0], int) else 0)):
        print("  %-5s %-34s %s"
              % (n, ", ".join("%.1f" % u for u in defer) or "none",
                 "; ".join("%.1f:%.1f-%.1f" % h for h in hs)))


def order_test():
    """Cut in a purely spatial order and count the cells -- no cost, no closure.

    Verticals left to right, then the rows from the top down.  On face 288 this
    gives 17 cells against the reference's 18 and 13 of 18 extents; on the k
    ladder it gives MoI's own cell count on 17 of 24 rungs.  That is better than
    every cost-driven policy (3 of 18 extents) and every closure (12 of 24,
    9 of 24), and it has nothing in it to tune.
    """
    import replay as rp

    want = {box(q) for q in cm.reference_cells()}
    region = ar.load(288)
    ref_u = [u for u, _, _ in cm.VERTICALS]
    ref_v = sorted({v for v, _, _ in cm.HORIZONTALS}, reverse=True)
    regions = [region]
    for pos in ref_u:
        rp.apply_line(regions, pos, "V")
    for v in ref_v:
        rp.apply_line(regions, v, "H")
    ours = {rp.box(r) for r in regions}
    print("\nspatial order: verticals left to right, then rows top down")
    print("  face 288: %d cells (MoI 18), extents %d/18"
          % (len(regions), len(ours & want)))

    data = json.load(open(LADDER))
    keys = sorted((k for k in data if k[2:].isdigit()), key=lambda s: int(s[2:]))
    print("  %-3s %5s %5s %s" % ("k", "MoI", "ours", ""))
    hit = 0
    for key in keys:
        k = int(key[2:])
        e = data[key]
        us = sorted(u for u in e["u"] if 1.0 < u < 424.0)
        vs = sorted((75.0 - v for v in e["v"] if 1e-6 < v < 73.5 - 1e-6),
                    reverse=True)
        regs = [rw.first_k(ar.load(288), k)]
        for u in us:
            rp.apply_line(regs, u, "V")
        for v in vs:
            rp.apply_line(regs, v, "H")
        ok = len(regs) == e["cells"]
        hit += 1 if ok else 0
        print("  %-3d %5d %5d %s" % (k, e["cells"], len(regs),
                                     "" if ok else "  <-- differs"))
    print("\n  %d of %d rungs" % (hit, len(keys)))


def main():
    out, rows, boxes = face_288()
    if "--order" in sys.argv:
        order_test()
    if "--fixpoints" in sys.argv:
        report_fixpoints(boxes, rows, [u for u, _, _ in cm.VERTICALS])
    if "--freedom" in sys.argv:
        freedom()
    if "--ladder" in sys.argv:
        ladder()


if __name__ == "__main__":
    main()
