"""Does the decompiled score explain the reference's own order?

`arc_recursion.candidates` is a transcription of tessellate2.c:1134-1190: the
cut leaves a whole edge at its parameter midpoint along the edge normal, and the
score is ``(prev + this + next) / 3 * 30 / tol`` plus the two corner penalties,
with 90 degrees worth 0 and 270 worth 10.  If the recursion is "pop a face, cut
the cheapest edge", then replaying the reference's order should find the
reference's line at the top of the list every time.

This walks the reference order one cut at a time and reports where that line
ranked in the face it was applied to, plus the line that outranked it.  A rank
of 1 means the score already decides; a high rank means the score is not what
MoI is minimising, and the numbers printed say by how much.

    python tests/_scratch/ref_rank.py
    python tests/_scratch/ref_rank.py --trace
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")
import arc_recursion as ar  # noqa: E402
import replay as rp  # noqa: E402


def line_of(row):
    _, _, _, _, e, _ = row
    d = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
    if abs(d[0]) < 1e-6:
        return "V", float(e["mid"][0])
    if abs(d[1]) < 1e-6:
        return "H", float(e["mid"][1])
    return "?", float("nan")


def who(region, axis, pos, tol=0.06):
    """Every candidate in ``region``, sorted by the decompiled score."""
    rows = ar.candidates(region)
    out = []
    for r in rows:
        a, p = line_of(r)
        if a == "?":
            continue
        out.append((r[0], a, p, r))
    out.sort(key=lambda q: (round(q[0], 6), q[3][1], q[3][2]))
    for k, (cost, a, p, r) in enumerate(out):
        if a == axis and abs(p - pos) < tol:
            return k + 1, out
    return None, out


def main():
    trace = "--trace" in sys.argv
    regions = [ar.load(288)]
    print("%-6s %-7s %8s %6s %8s  %s" % ("step", "line", "pos", "rank", "best", "the line that outranked it"))
    worst = 0
    at_min = over = cheaper_total = 0
    for step, (pos, axis) in enumerate(rp.REF_ORDER, 1):
        # the face this cut lands in: the one the line actually crosses
        target = None
        for region in regions:
            if len(region) <= 1:
                continue
            m = np.array([pos, 0.0]) if axis == "V" else np.array([0.0, pos])
            d = np.array([0.0, 1.0]) if axis == "V" else np.array([1.0, 0.0])
            left, right = ar.split_region(region, m, d)
            if left and right:
                target = region
                break
        if target is None:
            print("  !! %s %.1f crosses nothing" % (axis, pos))
            continue
        rank, rows = who(target, axis, pos)
        best = rows[0] if rows else None
        if rank is None:
            print("%-6d %-7s %8.1f %6s %8s  %s" % (step, axis, pos, "-",
                                                   "%.1f" % best[0] if best else "-",
                                                   "NOT A CANDIDATE in its face"))
            worst = max(worst, 999)
        else:
            nb = rows[0]
            below = sum(1 for c, _, _, _ in rows if c < rows[rank - 1][0] - 1e-6)
            cheaper_total += below
            at_min += below == 0
            over += below > 0
            note = "" if rank == 1 else "%s %.1f cost %.1f" % (nb[1], nb[2], nb[0])
            print("%-6d %-7s %8.1f %6d %8.1f  %s"
                  % (step, axis, pos, rank, nb[0], note))
            worst = max(worst, rank)
        if trace:
            for cost, a, p, _ in rows[:6]:
                print("        %s %7.2f  cost %8.1f" % (a, p, cost))
        rp.apply_line(regions, pos, axis)
    print("\ncells after the reference order: %d" % len(regions))
    print("worst rank along the reference order: %d" % worst)
    print("%d of %d lines sit at the minimum score of their face, %d do not; "
          "%d strictly cheaper candidates were passed over"
          % (at_min, len(rp.REF_ORDER), over, cheaper_total))


if __name__ == "__main__":
    main()
