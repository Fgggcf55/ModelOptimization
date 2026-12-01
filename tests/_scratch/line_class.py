"""The verticals are class representatives, and the class count is the answer.

Section 17.3 says every opening is bisected and only some use their own centre
line.  This file takes that literally and turns it into a partition.

Two openings' u centres are *the same line* when some single opening contains
both of them: slot 17 spans 96.8..112.2 and ring 6 spans 103.3..116.7, so 104.5
and 110 both sit inside ring 6 (and both inside slot 17) and there is no
distinguishing them from the geometry alone.  Union-find over that relation
collapses the 24 centres into a handful of classes, and the reference draws one
line per class -- never two, which is why the count is 12 and not 24.

What is left over is two questions, and the tool answers both:

  * does every class get a line?  If a class is missing from the reference, its
    openings must be split some other way -- by a row -- and that is checkable
    against the reference's own horizontals;
  * inside a class, which member is drawn?  That is a 0.5..8.5 mm choice with
    nothing in the geometry to decide it, so it is reported as the class's
    spread rather than guessed.

    python tests/_scratch/line_class.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import cut_model as cm
import first_fit6 as ff6


def openings(region):
    outer = ff6.outer_index(region)
    out = []
    for i, ring in enumerate(region):
        if i == outer:
            continue
        p = ring["pts"]
        out.append(dict(ring=i,
                        u0=float(p[:, 0].min()), u1=float(p[:, 0].max()),
                        v0=float(p[:, 1].min()), v1=float(p[:, 1].max()),
                        uc=float(0.5 * (p[:, 0].min() + p[:, 0].max()))))
    return out


def row_spans(boxes, verticals, v):
    """Where a row at depth ``v`` has to be cut: the dual of the class rule.

    A vertical splits every opening whose u extent straddles it.  An opening that
    straddles *nothing* -- it sits whole inside one gap between two verticals, or
    between a vertical and the plate's edge -- cannot be split by any vertical at
    all, so a row has to go through it.  The row is cut over exactly those gaps,
    and gaps that touch merge into one segment.

    The gaps at depth ``v`` are bounded only by the verticals that still *exist*
    at that depth: a vertical that stops at 55.8 does not bound anything above
    it.  That is what makes the two upper segments 164.5..222 and 234.5..344.5
    rather than 164.5..194.5 and 278..344.5.

    ``verticals`` is [(u, v0, v1)].
    """
    xs = sorted([0.0, 425.0] + [u for u, v0, v1 in verticals if v0 < v < v1])
    gaps = list(zip(xs, xs[1:]))
    need = []
    for o in boxes:
        if not o["v0"] < v < o["v1"]:
            continue
        for g0, g1 in gaps:
            if g0 <= o["u0"] and o["u1"] <= g1:
                need.append((g0, g1))
                break
    need.sort()
    # Two openings can fall in the same gap -- one row through it serves both --
    # and the merge below only joins *adjacent* gaps, so the duplicates have to
    # go first.  Without this a row that serves two openings in one gap is drawn
    # twice, and a repeated segment adds no cell when the graph is built.
    dedup = []
    for g in need:
        if not dedup or dedup[-1] != g:
            dedup.append(g)
    out = []
    for g0, g1 in dedup:
        if out and abs(g0 - out[-1][1]) < 1e-6:
            out[-1] = (out[-1][0], g1)
        else:
            out.append((g0, g1))
    return out


def classes(boxes, eps=0.05):
    parent = list(range(len(boxes)))

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    for i, a in enumerate(boxes):
        for j, b in enumerate(boxes):
            if j <= i:
                continue
            for mid in (a, b):
                if mid["u0"] + eps < b["uc"] < mid["u1"] - eps and \
                   mid["u0"] + eps < a["uc"] < mid["u1"] - eps:
                    union(i, j)
                    break
    groups = {}
    for i in range(len(boxes)):
        groups.setdefault(find(i), []).append(boxes[i])
    return [sorted(g, key=lambda o: o["uc"]) for g in groups.values()]


def main():
    region = ar.load(288)
    boxes = openings(region)
    cls = sorted(classes(boxes), key=lambda g: g[0]["uc"])
    ref_lines = [tuple(x) for x in cm.VERTICALS]
    ref_v = sorted({u for u, _, _ in ref_lines})
    ref_h = [(v, u0, u1) for v, u0, u1 in cm.HORIZONTALS]

    print("face 288: %d openings -> %d classes of u centre" % (len(boxes), len(cls)))
    print("  %-3s %-22s %-24s %-9s %s"
          % ("#", "members (uc)", "rings", "drawn", "spread"))

    hit = miss = 0
    for no, g in enumerate(cls):
        lo, hi = g[0]["uc"], g[-1]["uc"]
        drawn = [u for u in ref_v if lo - 1e-6 <= u <= hi + 1e-6]
        ok = bool(drawn)
        hit += 1 if ok else 0
        miss += 0 if ok else 1
        print("  %-3d %-22s %-24s %-9s %.1f mm"
              % (no + 1, " ".join("%.1f" % o["uc"] for o in g),
                 " ".join(str(o["ring"]) for o in g),
                 " ".join("%.1f" % u for u in drawn) if drawn else "MISSING", hi - lo))

    print("\n  %d of %d classes carry a vertical, %d do not" % (hit, len(cls), miss))

    # every opening is split by something: its class's vertical, or a row
    print("\n  openings not split by a vertical, and what splits them instead:")
    for g in cls:
        lo, hi = g[0]["uc"], g[-1]["uc"]
        if any(lo - 1e-6 <= u <= hi + 1e-6 for u in ref_v):
            continue
        for o in g:
            how = [("v=%.1f" % v) for v, u0, u1 in ref_h
                   if o["v0"] < v < o["v1"] and u0 <= o["u0"] and o["u1"] <= u1]
            print("    ring %-3d u %.1f..%.1f  v %.1f..%.1f  -> %s"
                  % (o["ring"], o["u0"], o["u1"], o["v0"], o["v1"],
                     ", ".join(how) if how else "nothing?!"))

    # and the converse: are the reference's horizontals exactly the ones those
    # skipped classes need, or do they split more than that?
    # the rows' own spans, from the same picture: a gap that holds an opening
    # whole is where a row has to go through
    print("\n  where each row is cut (a gap holding an opening whole):")
    hit = 0
    for v in sorted({vv for vv, _, _ in ref_h}):
        got = row_spans(boxes, ref_lines, v)
        want = [(u0, u1) for vv, u0, u1 in ref_h if abs(vv - v) < 0.1]
        same = len(got) == len(want) and all(
            abs(a - c) < 1e-6 and abs(b - d) < 1e-6 for (a, b), (c, d) in zip(got, want))
        hit += 1 if same else 0
        print("    v=%-5.1f derived %-40s reference %-30s %s"
              % (v, " ".join("%g..%g" % g for g in got) or "-",
                 " ".join("%g..%g" % g for g in want) or "-",
                 "same" if same else "DIFFERS"))
    print("    %d of %d rows have exactly the reference's span" % (hit, 2))

    print("\n  what each horizontal splits (a row's span must cover the opening):")
    for v, u0, u1 in ref_h:
        got = [o["ring"] for o in boxes
               if o["v0"] < v < o["v1"] and u0 <= o["u0"] and o["u1"] <= u1]
        print("    v=%-5.1f u %6.1f..%6.1f  splits rings %s"
              % (v, u0, u1, ",".join(map(str, got)) if got else "-"))


if __name__ == "__main__":
    main()
