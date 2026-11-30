"""Why is V222 never a candidate on face 288?

The reference cuts at x=222 (it is the border between two of its cells), but our
ring 2 offers only H55.8.  Call the split directly and print what comes back.

    python tests/_scratch/seek222.py 222
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
import primal_recursion as pr  # noqa: E402


def area_of(region):
    return sum(abs(float(ar.area(q["pts"]))) for q in region)


def main():
    pos = float(sys.argv[1]) if len(sys.argv) > 1 else 222.0
    region = ar.load(288)
    m = np.array([pos, 0.0])
    d = np.array([0.0, 1.0])
    left, right = pr.split_region(region, m, d)
    print("split at V%.1f -> left %d rings (area %.1f), right %d rings (area %.1f)"
          % (pos, len(left), area_of(left), len(right), area_of(right)))
    for name, piece in (("left", left), ("right", right)):
        if not piece:
            print("  %s: EMPTY" % name)
            continue
        for k, ring in enumerate(piece):
            pts = ring["pts"]
            print("  %s ring %d  %2d pts  u %7.2f..%7.2f  v %6.2f..%6.2f  area %8.1f"
                  % (name, k, len(pts), pts[:, 0].min(), pts[:, 0].max(),
                     pts[:, 1].min(), pts[:, 1].max(), abs(float(ar.area(pts)))))
    # and what the candidate generator says about ring 2 in particular
    ring = region[2]
    print("\nring 2 has %d runs:" % len(pr.__dict__.get("x", []) if False else ar.runs(ring)))
    for i, j, e, span, cuttable in ar.runs(ring):
        d2 = (e["nrm"] / max(float(np.hypot(*e["nrm"])), 1e-12)) if "nrm" in e else None
        axis = "-"
        if d2 is not None:
            axis = "V" if abs(d2[0]) < 1e-6 else ("H" if abs(d2[1]) < 1e-6 else "?")
        pos2 = float(e["mid"][0]) if axis == "V" else float(e["mid"][1])
        print("   run %2d..%2d  %s %8.2f  len %6.3f  cuttable %s  line %s"
              % (i, j, axis, pos2, span, cuttable, e.get("line")))


if __name__ == "__main__":
    main()
