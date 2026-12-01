"""Each of the reference's fourteen lines is the normal at a whole edge's midpoint.

No list of positions in this file: the lines are *derived* from the geometry and
then compared to the reference.  `candidates()` (a transcription of
`tessellate2.c:1134-1190`) already knows the rule -- a cut leaves a whole edge at
its parameter midpoint, along that edge's normal -- so this asks the only
question left at this level: does every one of the fourteen lines come out of
that rule, and which ring supplies it.

14/14 means the placement is derived rather than fitted.  The candidate lines
that are *not* used are printed too.  Most are opening centres that lost a tie,
but the plate's own mid-lines (V 212.5, H 38.2) are in there as well -- so
"cut the plate down the middle" is not the rule either, and on this face the
outer boundary supplies no cut at all.

    ./runtime/python.exe tests/_scratch/ref_origin.py
    ./runtime/python.exe tests/_scratch/ref_origin.py --verbose
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402

TOL = 0.06


def line_of(row):
    e = row[4]
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(e["mid"][0])
    if abs(d[1]) < 1e-6:
        return "H", float(e["mid"][1])
    return "?", float("nan")


def main():
    verbose = "--verbose" in sys.argv
    region = ar.load(288)
    rows = ar.candidates(region)
    lines = {}
    for r in rows:
        a, p = line_of(r)
        if a == "?":
            continue
        lines.setdefault((a, round(p, 2)), []).append(r)

    want, seen = [], set()
    for axis, pos in ([("V", u) for u, _, _ in VERTICALS]
                      + [("H", v) for v, _, _ in HORIZONTALS]):
        if (axis, round(pos, 2)) not in seen:
            seen.add((axis, round(pos, 2)))
            want.append((axis, pos))
    hit = 0
    print("%-2s %8s  %-28s %s" % ("ln", "pos", "supplied by", "the edge it leaves from"))
    for axis, pos in want:
        got = None
        for (a, p), rs in lines.items():
            if a == axis and abs(p - pos) < TOL:
                got = (p, rs[0])
                break
        if got is None:
            print("%-2s %8.1f  %-28s %s" % (axis, pos, "-", "NOT a midpoint+normal line"))
            continue
        hit += 1
        p, r = got
        e = r[4]
        print("%-2s %8.2f  ring %-2d edge len %6.2f  %s (%.2f, %.2f) nrm %s"
              % (axis, p, r[1], e["len"],
                 "V" if axis == "V" else "H", e["mid"][0], e["mid"][1],
                 "[%g, %g]" % (e["nrm"][0], e["nrm"][1])))
        if verbose:
            for extra in lines[(axis, p)][1:]:
                print("        also from ring %d, len %.2f" % (extra[1], extra[4]["len"]))

    used_u = {round(u, 2) for u, _, _ in VERTICALS}
    used_v = {round(v, 2) for v, _, _ in HORIZONTALS}
    spare = sorted({(a, p) for (a, p) in lines
                    if not ((a == "V" and any(abs(p - u) < TOL for u in used_u))
                            or (a == "H" and any(abs(p - v) < TOL for v in used_v)))})
    print("\ncandidate lines never used: %s" % [("%s %.1f" % q) for q in spare])
    print("%d of %d reference lines are a whole edge's midpoint + normal" % (hit, len(want)))
    assert hit == len(want), "placement rule lost: %d/%d" % (hit, len(want))
    print("PASS: placement is derived, not fitted")


if __name__ == "__main__":
    main()
