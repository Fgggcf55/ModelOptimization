"""Three oracle-free objectives, ranked against the one answer MoI gives.

Section 62 showed the map wait -> (row segmentation, deferred set) is injective
over all 4096 choices, and that exactly one choice reproduces MoI's export.  So
the question is no longer "which key" but "which objective", and the candidates
have to be scored on the same sweep:

  cells      how many pieces -- the oldest criterion, and section 59 killed it
             as a judge of waiting because seven singles tie at 18
  rowlen     total length of the horizontal cuts, i.e. "the row lands wherever
             it can", which is section 60.4's dangling test read as a total
  inside     openings that end up wholly inside one piece -- a hole must be cut
             or closed, so this should be zero everywhere and is checked, not
             assumed

    python tests/_scratch/rowmax.py
"""
import sys
import time

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import arc_recursion as ar  # noqa: E402
import cut_model as cm  # noqa: E402
import line_class as lc  # noqa: E402
import phase_order as po  # noqa: E402
import replay as rp  # noqa: E402
import row_walk as rw  # noqa: E402
import vcover  # noqa: E402

WANT = {194.5, 304.5}
MARGIN = 0.3


def inside_count(cells, openings):
    """Openings whose whole box sits strictly inside one piece's outer box."""
    n = 0
    for o in openings:
        for cell in cells:
            bb = rp.box(cell)
            if (bb[0] < o["u0"] - MARGIN and o["u1"] + MARGIN < bb[1]
                    and bb[2] < o["v0"] - MARGIN and o["v1"] + MARGIN < bb[3]):
                n += 1
                break
    return n


def main():
    region = ar.load(288)
    openings = lc.openings(region)
    us = sorted(u for u, _, _ in cm.VERTICALS)
    rows = po.live_rows(openings, [g["mid"] for g in rw.predict(region)["cuts"]], us)
    print("verticals %s" % ["%.1f" % u for u in us])
    print("rows      %s" % [round(v, 2) for v in rows])
    print()

    out, t0 = [], time.time()
    for mask in range(1 << len(us)):
        wait = {us[j] for j in range(len(us)) if (mask >> j) & 1}
        cells = po.run(region, rows, us, wait)
        _, hs = vcover.spans_of([rp.box(c) for c in cells])
        rowlen = sum(b - a for _, iv in hs for a, b in iv)
        out.append((len(cells), round(rowlen, 1), inside_count(cells, openings),
                    sorted(wait)))
    print("4096 subsets in %.0fs" % (time.time() - t0))
    print()

    ref = [r for r in out if set(r[3]) == WANT][0]
    print("the answer %s -> cells %d  rowlen %.1f  inside %d" % (ref[3], ref[0], ref[1], ref[2]))
    print()

    for name, idx, best in (("rowlen (max)", 1, max), ("cells (max)", 0, max)):
        vals = sorted({r[idx] for r in out}, reverse=True)
        print("%s: top values %s" % (name, ["%.1f" % v if idx else v for v in vals[:4]]))
        rank = vals.index(ref[idx]) + 1
        tied = [r for r in out if r[idx] == ref[idx]]
        better = [r for r in out if best(r[idx], ref[idx]) == r[idx] and r[idx] != ref[idx]]
        print("   reference ranks %d of %d distinct values; %d subsets tie it; %d beat it"
              % (rank, len(vals), len(tied), len(better)))
        if better[:4]:
            print("   beat it, e.g. %s"
                  % "; ".join("%s %s" % (r[idx], ["%.1f" % x for x in r[3]]) for r in better[:3]))
        print()

    zero = [r for r in out if r[2] == 0]
    print("inside == 0: %d of %d subsets (reference inside %d)"
          % (len(zero), len(out), ref[2]))
    print("inside distribution %s"
          % sorted({r[2] for r in out}))

    top = sorted(out, key=lambda r: (-r[1], r[0]))[:5]
    print()
    print("top 5 by rowlen:")
    for r in top:
        print("   rowlen %6.1f  cells %2d  inside %d  wait %s"
              % (r[1], r[0], r[2], ["%.1f" % x for x in r[3]] or "-"))


if __name__ == "__main__":
    main()
