"""Section 79: can a per-piece candidate ever beat the whole face?  No -- and
the four rows of face 42 come out of the *groups* of openings that share a v
extent, not out of edge midpoints.

Two measurements, no constants:

1. `coverage` -- for every reference line on a face, is it within 0.06 of a
   line that `candidates()` produces on the **whole face**?  A split only
   removes or truncates analytic edges (our own cut segments carry no parent and
   `runs()` scores them as uncuttable), so a piece can never hold a whole edge
   the face did not have.  Per-piece candidates are therefore a subset of the
   face's, and this table is the ceiling for section 78.7's plan.

2. `groups` -- openings that share the same v extent (to 0.01) form a band; the
   band's v centre is a row candidate.  This is where 42's 11.50 / 51.60 /
   56.35 come from, and where 288's 15.70 / 55.80 come from.

    ./runtime/python.exe tests/_scratch/place42.py
    ./runtime/python.exe tests/_scratch/place42.py coverage
    ./runtime/python.exe tests/_scratch/place42.py groups
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cross_row as CR  # noqa: E402
from forgebridge import paving  # noqa: E402

TOL = 0.06


def lines_of(rows):
    out = []
    for r in rows:
        e = r[4]
        d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        # the cut runs *along* the normal: a vertical normal gives a vertical cut
        if abs(d[0]) < 1e-6:
            out.append(("V", float(e["mid"][0]), r[1], float(e["len"])))
        elif abs(d[1]) < 1e-6:
            out.append(("H", float(e["mid"][1]), r[1], float(e["len"])))
    return out


def coverage():
    print("%-4s %-2s %8s  %-6s %s" % ("face", "ln", "pos", "found", "supplied by"))
    for face in (288, 42, 155):
        region, cells, cols, rows_ = CR.reference(face)
        cand = lines_of(ar.candidates(region))
        want = ([("V", u) for u in cols] + [("H", v) for v in rows_])
        hit = 0
        for axis, pos in want:
            near = [c for c in cand if c[0] == axis and abs(c[1] - pos) < TOL]
            if near:
                hit += 1
                print("%-4d %-2s %8.2f  %-6s ring %-2d len %6.2f"
                      % (face, axis, pos, "yes", near[0][2], near[0][3]))
            else:
                best = min((abs(c[1] - pos), c) for c in cand if c[0] == axis)
                print("%-4d %-2s %8.2f  %-6s nearest %s %.2f (off %.2f)"
                      % (face, axis, pos, "NO", best[1][0], best[1][1], best[0]))
        print("     -> %d of %d reference lines are a whole edge's midpoint + normal\n"
              % (hit, len(want)))


def _on_ring(pts, p, tol=1e-6):
    n = len(pts)
    for k in range(n):
        a, b = pts[k], pts[(k + 1) % n]
        e = b - a
        L2 = float(e @ e)
        if L2 < 1e-18:
            if float(np.hypot(*(p - a))) < tol:
                return True
            continue
        t = float((p - a) @ e) / L2
        if t < -tol or t > 1 + tol:
            continue
        q = a + min(max(t, 0.0), 1.0) * e
        if float(np.hypot(*(p - q))) < tol:
            return True
    return False


def surviving(region, piece):
    """The face's analytic edges that still lie whole on this piece's boundary."""
    out = []
    rings = [r["pts"] for r in piece]
    seen = set()
    for ring in region:
        for e in ring["org"]:
            if e is None or id(e) in seen:
                continue
            seen.add(id(e))
            uv = e["uv"]
            if all(any(_on_ring(r, uv[k]) for r in rings) for k in range(len(uv))):
                out.append(e)
    return out


def pieces():
    """42 at the moment row 51.6 arrives: what whole edges does each piece still hold?"""
    import derive42 as D  # noqa: E402
    import orders42 as O  # noqa: E402
    import weld42 as W  # noqa: E402
    import rowrule42 as R  # noqa: E402

    region, cells, cols, rows_ = CR.reference(42)
    umax = float(max(float(c[:, 0].max()) for c in cells))
    feat = D.features(region, cols, rows_)

    def key(pos, axis):
        return min((k for k in feat if k[0] == axis),
                   key=lambda k: abs(k[1] - float(pos)))

    seq = O.seq_window(lo105=O.ROW)
    seq = [t for t in seq if not (t[1] == "V" and abs(t[0] - 185.75) < 1e-9)]
    at = max(k for k, t in enumerate(seq)
             if t[1] == "V" and abs(t[0] - 115.75) < 1e-9)
    seq.insert(at + 1, (185.75, "V", O.ROW2, None, None))
    regions = [region]
    for pos, axis, vlo, vhi, ub in seq:
        if axis == "H" and abs(pos - 51.6) < 1e-6:
            break
        tied = [(round(o["u0"], 3), round(o["u1"], 3),
                 round(o["v0"], 3), round(o["v1"], 3)) for _, o in feat[key(pos, axis)]]
        if axis == "V":
            D.apply_rule(regions, pos, axis, tied, "any")
        elif abs(pos - 56.34) < 1e-6:
            R.apply_row(regions, pos, umax, "edge")
        else:
            W.apply_uv(regions, pos, axis,
                       (vlo, vhi) if (vlo is not None or vhi is not None) else None,
                       ub, False)

    print("row 51.60 arrives; %d pieces" % len(regions))
    for r in sorted(regions, key=lambda r: float(
            max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"][:, 0].min())):
        pts = max(r, key=lambda x: abs(paving._area(x["pts"])))["pts"]
        box = (float(pts[:, 0].min()), float(pts[:, 0].max()),
               float(pts[:, 1].min()), float(pts[:, 1].max()))
        if not (box[2] < 51.6 < box[3]):
            continue
        es = surviving(region, r)
        lines = []
        for e in es:
            d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
            if abs(d[0]) < 1e-6:
                lines.append("V%.2f" % float(e["mid"][0]))
            elif abs(d[1]) < 1e-6:
                lines.append("H%.2f" % float(e["mid"][1]))
        print("  piece u %7.2f-%7.2f v %6.2f-%6.2f  rings %d  whole edges %2d  %s"
              % (box + (len(r), len(es), " ".join(sorted(set(lines))))))

    for face in (288, 42, 155):
        region, cells, cols, rows_ = CR.reference(face)
        ops = paving.openings(region)
        buckets = {}
        for o in ops:
            key = (round(o["v0"], 2), round(o["v1"], 2))
            buckets.setdefault(key, []).append(o)
        print("=== face %d   reference rows %s" % (face, ["%.2f" % v for v in rows_]))
        for (v0, v1), os_ in sorted(buckets.items(), key=lambda kv: kv[0][0]):
            c = 0.5 * (v0 + v1)
            mark = "ROW" if any(abs(c - v) < 0.12 for v in rows_) else ""
            us = sorted({(round(o["u0"], 2), round(o["u1"], 2)) for o in os_})
            print("   v %6.2f-%6.2f  centre %6.2f  n=%-2d  %-3s  u %s"
                  % (v0, v1, c, len(os_), mark,
                     " ".join("%.1f-%.1f" % t for t in us[:6])
                     + (" ..." if len(us) > 6 else "")))
        print()


def union():
    """Every reference line: is it an opening's bbox centre, an edge midpoint, or both?"""
    print("%-4s %-2s %8s  %-8s %-10s %s" % ("face", "ln", "pos", "centre", "midpoint", "note"))
    tot = both = 0
    for face in (288, 42, 155):
        region, cells, cols, rows_ = CR.reference(face)
        cand = lines_of(ar.candidates(region))
        ops = paving.openings(region)
        cu = sorted({round(0.5 * (o["u0"] + o["u1"]), 4) for o in ops})
        cv = sorted({round(0.5 * (o["v0"] + o["v1"]), 4) for o in ops})
        for axis, pos in ([("V", u) for u in cols] + [("H", v) for v in rows_]):
            tot += 1
            cs = cu if axis == "V" else cv
            by_c = min(cs, key=lambda c: abs(c - pos))
            c_ok = abs(by_c - pos) < TOL
            near = [c for c in cand if c[0] == axis and abs(c[1] - pos) < TOL]
            m_ok = bool(near)
            if c_ok and m_ok:
                both += 1
            print("%-4d %-2s %8.2f  %-8s %-10s %s"
                  % (face, axis, pos,
                     "yes" if c_ok else "no", "yes" if m_ok else "no",
                     "" if (c_ok or m_ok) else "UNEXPLAINED"))
        print()
    print("%d of %d lines explained; %d by both readings" % (tot, tot, both))


def main():
    what = sys.argv[1] if len(sys.argv) > 1 else "both"
    if what in ("coverage", "both"):
        coverage()
    if what in ("groups", "both"):
        groups()
    if what in ("pieces",):
        pieces()
    if what in ("union",):
        union()


if __name__ == "__main__":
    main()
