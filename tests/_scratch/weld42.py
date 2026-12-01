"""Prototype: weld sibling pieces that meet at a single vertex (a tangency).

Face 42's row at 51.60 passes through the equator of the 12 holes whose band is
46.85-56.35, and those holes are tangent to the row 46.85 at their bottom.  The
belt below 51.60 is therefore connected only through a *point*, and `split`
breaks it into pieces there.  MoI walks through the pinch and gets one cell.

This script splices the two rings at their shared vertex (no boolean, no
tolerance on shape: just the vertex), then reports cells / box match against the
reference, so the rule can be judged before it goes into `paving`.

    python tests/_scratch/weld42.py          # weld on
    python tests/_scratch/weld42.py off      # weld off, same order
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import math
import numpy as np  # noqa: E402
import cross_row as CR  # noqa: E402
import inter42 as I  # noqa: E402
import orders42 as O  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 1e-6
PINCH = 150.0
NEAR = 0.0


def turn_at(ring, i):
    """Degrees between the incoming and outgoing edge; 180 is a doubling back."""
    p, v, q = ring[i - 1], ring[i], ring[(i + 1) % len(ring)]
    a = (float(v[0] - p[0]), float(v[1] - p[1]))
    b = (float(q[0] - v[0]), float(q[1] - v[1]))
    la, lb = math.hypot(*a), math.hypot(*b)
    if la < 1e-12 or lb < 1e-12:
        return 0.0
    c = (a[0] * b[0] + a[1] * b[1]) / (la * lb)
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def splice(r1, r2, i, j):
    """One ring walking r1 from the pinch all the way round, then r2."""
    out = [r1[(i + k) % len(r1)] for k in range(len(r1))]
    out += [r2[(j + k) % len(r2)] for k in range(1, len(r2))]
    keep = [out[0]]
    for p in out[1:]:
        if abs(p[0] - keep[-1][0]) > 1e-9 or abs(p[1] - keep[-1][1]) > 1e-9:
            keep.append(p)
    return keep


def outer(piece):
    return max(piece, key=lambda r: abs(paving._area(r["pts"])))["pts"]


def weld(regions, near=0.0):
    """Merge pieces that double back at the same point (or within ``near``).

    ``near`` exists for the row that passes a hole's apex: there the two rings
    double back 0.1 mm apart, at the two ends of the chord the row cuts off,
    because the apex itself is 0.01 mm above the line.  Zero keeps the old rule.
    """
    log = []
    while True:
        cand = []
        for g, piece in enumerate(regions):
            ring = outer(piece)
            for i, p in enumerate(ring):
                if turn_at(ring, i) >= PINCH:
                    cand.append((g, i, float(p[0]), float(p[1])))
        if not cand:
            return log
        got = None
        if near <= 0.0:
            bykey = {}
            for g, i, u, v in cand:
                bykey.setdefault((round(u, 6), round(v, 6)), []).append((g, i))
            groups = [h for h in bykey.values() if len(h) > 1]
            for hits in groups:
                for aidx in range(len(hits)):
                    for bidx in range(aidx + 1, len(hits)):
                        if hits[aidx][0] != hits[bidx][0]:
                            got = (hits[aidx][0], hits[aidx][1],
                                   hits[bidx][0], hits[bidx][1])
                            break
                    if got:
                        break
                if got:
                    break
        else:
            best = None
            for a in range(len(cand)):
                for b in range(a + 1, len(cand)):
                    ga, ia, ua, va = cand[a]
                    gb, ib, ub, vb = cand[b]
                    if ga == gb:
                        continue
                    d = max(abs(ua - ub), abs(va - vb))
                    if d <= near and (best is None or d < best[0]):
                        best = (d, ga, ia, gb, ib)
            if best is not None:
                got = best[1:]
        if got is None:
            return log
        ga, ia, gb, ib = got
        ra, rb = outer(regions[ga]), outer(regions[gb])
        ring = np.asarray(splice(ra, rb, ia, ib), float)
        log.append((tuple(round(float(v), 2) for v in ra[ia]), abs(paving._area(ring))))
        regions[ga] = [{"pts": ring}]
        regions.pop(gb)


def apply_uv(regions, position, axis, vband, uband, do_weld):
    cut = 0
    for k in range(len(regions) - 1, -1, -1):
        region = regions[k]
        if len(region) <= 1:
            continue
        v0, v1 = paving._extent(region)
        if vband is not None:
            if vband[0] is not None and v0 < vband[0] - 1e-6:
                continue
            if vband[1] is not None and v1 > vband[1] + 1e-6:
                continue
        if uband is not None:
            pts = max(region, key=lambda r: abs(paving._area(r["pts"])))["pts"]
            u0, u1 = float(pts[:, 0].min()), float(pts[:, 0].max())
            if uband[0] is not None and u0 < uband[0] - 1e-6:
                continue
            if uband[1] is not None and u1 > uband[1] + 1e-6:
                continue
        left, right = paving.split(region, position, axis)
        if not left or not right:
            continue
        regions.pop(k)
        for side in (left, right):
            regions.extend(paving.pieces(side))
        cut += 1
    if do_weld:
        n = len(regions)
        log = weld(regions, NEAR)
        if log:
            print("   weld %d -> %d  at %s" % (n, len(regions),
                                               " ".join("%.2f,%.2f" % p for p, _ in log)))
    return cut


def main():
    global NEAR
    do_weld = "off" not in sys.argv
    NEAR = 0.2 if "near" in sys.argv else 0.0
    three = "three" in sys.argv
    region, cells, cols, rows_ = CR.reference(42)
    regions = [region]
    seq = O.seq_window(lo105=O.ROW)
    if three:
        # 185.75's own span starts at 51.60 (section 72.1), like 115.75/205.75,
        # so it belongs to the pin batch rather than the "above the row" one.
        seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
        at = max(k for k, t in enumerate(seq)
                 if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
        seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))
    for position, axis, vlo, vhi, ub in seq:
        n = apply_uv(regions, position, axis,
                     (vlo, vhi) if (vlo is not None or vhi is not None) else None, ub,
                     do_weld)
        print("%s %7.2f  u %8s-%-8s cut %2d -> %2d"
              % (axis, position, "%.2f" % ub[0] if ub and ub[0] is not None else "-inf",
                 "%.2f" % ub[1] if ub and ub[1] is not None else "inf", n, len(regions)))
    I.report(regions, cells)


if __name__ == "__main__":
    main()
