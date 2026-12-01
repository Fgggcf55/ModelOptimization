"""Which class keeps its vertical: the opening is already cut by something else.

Section 44 established that the number of verticals is the number of classes minus
the classes handed to rows, but not *which* class is handed over.  It turns out the
question is not asked per class at all -- it is asked per opening, and the answer
is yes or no for a reason visible on the face:

    an opening does not need a cut of its own when something already passes
    through it.

"Through it" is meant literally: a horizontal segment here must also be at a depth
where the opening is (the upper row's cuts pass over the lower slots and cut
nothing), and a vertical of another class must land strictly inside the opening's
u range.  A row that ends inside an opening cuts it just as well as one that
crosses it, which is how ring 16 (276.8..292.2) is cut by the row ending at 278.

One opening is the exception that proves the rule: ring 19 is cut in half by the
row ending at 234.5 and still keeps its vertical -- because 234.5 is where two
rows *end*, and a segment cannot end in mid-air.  A row's end has to land on a
line, so the line exists even though the opening does not need it.

    ./runtime/python.exe tests/_scratch/gap_rule.py
"""

import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar
import cut_model as cm
import line_class as lc

EPS = 1e-6


def main():
    region = ar.load(288)
    boxes = lc.openings(region)
    cls = lc.classes(boxes)
    ref_u = sorted({round(u, 1) for u, _, _ in cm.VERTICALS})
    hs = [tuple(x) for x in cm.HORIZONTALS]

    # Where a row ends, a line has to exist -- otherwise the row hangs in the air.
    ends = sorted({u for v, a, b in hs for u in (a, b)})

    def covered(o, own):
        """Is this opening already cut by a line that is not its own vertical?"""
        hits = []
        for v, a, b in hs:
            if not (o["v0"] + EPS < v < o["v1"] - EPS):
                continue                       # the row passes above/below it
            lo, hi = max(a, o["u0"]), min(b, o["u1"])
            # Any overlap along u cuts the opening -- one that swallows it whole
            # (ring 18) just as much as one that ends inside it (ring 16).
            if hi - lo > EPS:
                hits.append("row at %.1f (%.1f..%.1f)" % (v, a, b))
                break
        for u in ref_u:
            if abs(u - own) <= 0.1:
                continue
            if o["u0"] + EPS < u < o["u1"] - EPS:
                hits.append("vertical %.1f" % u)
                break
        return hits

    print("  %-6s %-16s %-16s %-8s %s"
          % ("ring", "u range", "v range", "verdict", "why"))
    ok = 0
    total = 0
    for o in sorted(boxes, key=lambda q: q["ring"]):
        own = round(o["uc"], 1)
        is_end = any(abs(own - e) <= 0.1 for e in ends)
        drawn = any(abs(own - r) <= 0.1 for r in ref_u)
        hits = covered(o, own)
        if is_end:
            verdict = True
            why = "a row ends here, so the line must exist"
        elif hits:
            verdict = False
            why = "already cut by " + hits[0]
        else:
            verdict = True
            why = "nothing passes through it"
        total += 1
        ok += 1 if verdict == drawn else 0
        print("  %-6d %7.1f..%-7.1f %7.1f..%-7.1f %-8s %s%s"
              % (o["ring"], o["u0"], o["u1"], o["v0"], o["v1"],
                 "draw" if verdict else "skip", why,
                 "" if verdict == drawn else "   <-- reference says "
                 + ("draw" if drawn else "skip")))

    print("\n  %d of %d openings agree with the reference" % (ok, total))

    # Per class, since a class is drawn if any of its members is.
    print("\n  per class:")
    for gi, g in enumerate(sorted(cls, key=lambda g: g[0]["uc"])):
        own = round(g[0]["uc"], 1)
        drawn = any(any(abs(round(o["uc"], 1) - r) <= 0.6 for r in ref_u) for o in g)
        ends_hit = any(any(abs(round(o["uc"], 1) - e) <= 0.6 for e in ends) for o in g)
        why = ("row end" if ends_hit else
               "; ".join(sorted({h for o in g for h in covered(o, round(o["uc"], 1))}))
               or "nothing through it")
        print("  class %-2d  %5.1f  %-5s  %s"
              % (gi + 1, own, "draw" if drawn else "skip", why))


if __name__ == "__main__":
    main()
