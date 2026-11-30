"""Print face 288's ring 2 in full: every run with its geometry, plus the ring's bbox.

Section 35 established ring 2 offers V222 (two semicircular sides) and H55.8 (two
short straight sides).  That reading is odd enough to be worth one dump: which
edge sits where, and what the ring actually looks like.

    python tests/_scratch/dump_ring.py 2
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402


def main():
    ri = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    region = ar.load(288)
    ring = region[ri]
    p = ring["pts"]
    print("ring %d: %d pts   u %7.2f..%7.2f  v %6.2f..%6.2f  area %8.2f"
          % (ri, len(p), p[:, 0].min(), p[:, 0].max(),
             p[:, 1].min(), p[:, 1].max(), ar.area(p)))
    for i, j, e, span, cuttable in ar.runs(ring):
        n = e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)
        axis = "V" if abs(n[0]) < 1e-6 else ("H" if abs(n[1]) < 1e-6 else "?")
        pos = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        print("  run %2d..%2d  %s %8.3f  mid (%7.2f,%6.2f)  len %7.3f  chord %7.3f"
              "  %-4s  cut %s  real %s"
              % (i, j, axis, pos, e["mid"][0], e["mid"][1], e["len"], span,
                 "line" if e.get("line") else "arc", cuttable,
                 ar.__dict__ and True))
    print("  pts:")
    for k, q in enumerate(p):
        print("    %3d (%8.3f, %7.3f)" % (k, q[0], q[1]))


if __name__ == "__main__":
    main()
