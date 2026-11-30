"""Twelve lines for twenty-four holes: what does the reference's set actually cover?

Our lines-only run cuts fourteen verticals and misses exactly the four holes
that can only be cut through an arc (56, 110, 222, 278), while adding five
verticals the reference never makes.  So the question is no longer "which edge
comes first" but "what is the set of lines for".  This measures the second half:

  * for every reference line, which rings of face 288 does it actually split;
  * for every ring, which of the reference's lines split it;
  * whether the twelve lines cover all twenty-four holes, and how much slack
    there is (holes pierced by two lines, holes pierced by none).

Read-only: no cutting, no MoI.

    python tests/_scratch/cover.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402

LINES = ([("V", u) for u in sorted({u for u, _, _ in VERTICALS})] +
         [("H", v) for v in sorted({v for v, _, _ in HORIZONTALS})])


def main():
    region = ar.load(288)
    want = [(a, p) for a, p in LINES]
    print("reference lines: %d  (%d V, %d H)"
          % (len(want), sum(1 for a, _ in want if a == "V"),
             sum(1 for a, _ in want if a == "H")))
    cover = {ri: [] for ri in range(len(region))}
    print("\n%-2s %4s %9s %9s  %s" % ("ln", "ax", "pos", "rings", "which"))
    for a, p in want:
        m = np.array([p, 0.0]) if a == "V" else np.array([0.0, p])
        d = np.array([0.0, 1.0]) if a == "V" else np.array([1.0, 0.0])
        hit = []
        for ri, ring in enumerate(region):
            chains, _ = pr.chains_of(ring, m, d)
            if chains:
                hit.append(ri)
                cover[ri].append("%s%.1f" % (a, p))
        print("%-2s %4s %9.2f %9d  %s"
              % ("", a, p, len(hit), hit))
    print("\nper ring:")
    for ri, ring in enumerate(region):
        p = ring["pts"]
        print("  ring %2d  u %7.2f..%7.2f  v %6.2f..%6.2f  pierced by %d: %s"
              % (ri, p[:, 0].min(), p[:, 0].max(), p[:, 1].min(), p[:, 1].max(),
                 len(cover[ri]), cover[ri]))
    bare = [ri for ri in range(1, len(region)) if not cover[ri]]
    twice = [ri for ri in range(1, len(region)) if len(cover[ri]) > 1]
    print("\nholes covered: %d/%d   uncovered: %s   pierced twice: %s"
          % (len(region) - 1 - len(bare), len(region) - 1, bare, twice))


if __name__ == "__main__":
    main()
