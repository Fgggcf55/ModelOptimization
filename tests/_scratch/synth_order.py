"""Which hole's centre line does MoI cut first, when two holes both offer one?

Section 31 left exactly one variable: the order the old hole rings are walked in.
On face 288 that order cannot be read directly -- the first cut is a slot, not a
hole -- so measure it on a plate with two square holes whose centre lines are the
only cuts available.  Each run prints the cells in the order MoI wrote them, which
is the order they were finished, and so the order the cuts happened.

    python tests/_scratch/synth_order.py A     # right-up vs left-down
    python tests/_scratch/synth_order.py B     # same u, different v
    python tests/_scratch/synth_order.py C     # far apart
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import moi_oracle2  # noqa: E402
import obj_order  # noqa: E402
import synth_probe  # noqa: E402

OUT_STP = "D:/moi_capture/_oracle/synth_order.stp"
OUT_OBJ = "D:/moi_capture/_oracle/synth_order.obj"

CASES = {
    # name: (plate w, d, holes [(cx, cz, w, h)])
    "A": (120.0, 60.0, [(90.0, 45.0, 16.0, 16.0), (30.0, 15.0, 16.0, 16.0)]),
    "B": (120.0, 60.0, [(60.0, 45.0, 16.0, 16.0), (60.0, 15.0, 16.0, 16.0)]),
    "C": (140.0, 60.0, [(105.0, 45.0, 16.0, 16.0), (20.0, 15.0, 16.0, 16.0)]),
    "D": (140.0, 60.0, [(20.0, 45.0, 16.0, 16.0), (105.0, 15.0, 16.0, 16.0)]),
    "G": (140.0, 60.0, [(30.0, 30.0, 40.0, 40.0), (100.0, 30.0, 16.0, 16.0)]),
}


def main():
    key = sys.argv[1] if len(sys.argv) > 1 else "A"
    pw, pd, holes = CASES[key]
    writer = STEPControl_Writer()
    writer.Transfer(synth_probe.plate(holes, pw, pd), STEPControl_AsIs)
    writer.Write(OUT_STP)
    moi_oracle2.run(OUT_STP, OUT_OBJ)
    order = obj_order.cells_in_order(OUT_OBJ)
    print("case %s  plate %.0f x %.0f  holes %s" % (key, pw, pd, holes))
    u0 = min(q[0] for q in order)
    v0 = min(q[2] for q in order)
    want_u = sorted({cx for cx, cz, w, h in holes})
    want_v = sorted({cz for cx, cz, w, h in holes})
    print("  hole centre lines: u %s  v %s" % (want_u, want_v))
    print("  %d cells in file order:" % len(order))
    for i, q in enumerate(order):
        u1, u2, v1, v2 = q[0] - u0, q[1] - u0, q[2] - v0, q[3] - v0
        tag = []
        for w in want_u:
            if abs(u1 - w) < 0.15 or abs(u2 - w) < 0.15:
                tag.append("u%.0f" % w)
        for w in want_v:
            if abs(v1 - w) < 0.15 or abs(v2 - w) < 0.15:
                tag.append("v%.0f" % w)
        print("   %2d  u %6.2f..%6.2f  v %6.2f..%6.2f   %s"
              % (i, u1, u2, v1, v2, " ".join(tag)))
    us = sorted({round(q[0], 2) for q in order} | {round(q[1], 2) for q in order})
    vs = sorted({round(q[2], 2) for q in order} | {round(q[3], 2) for q in order})
    print("  u breaks %s" % [u - u0 for u in us])
    print("  v breaks %s" % [v - v0 for v in vs])


if __name__ == "__main__":
    main()
