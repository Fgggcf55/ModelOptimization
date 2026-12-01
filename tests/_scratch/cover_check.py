"""Is every opening on face 288 either cut at its centre or crossed by a cut?

The reference leaves four of the seven flat slots without a vertical of their own
(138 / 166 / 194 / 250) while cutting the other three.  Before asking why, this
checks the weaker property that has no free parameters: no opening is left
untouched.  Each opening either owns a line in the reference set or is crossed by
one, and the second column says which line does the crossing.

    ./runtime/python.exe tests/_scratch/cover_check.py
"""
import sys

import numpy as np

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import k_ladder as K  # noqa: E402
import replay as rp  # noqa: E402
from OCP.BRep import BRep_Tool  # noqa: E402
from OCP.TopAbs import TopAbs_VERTEX  # noqa: E402
from OCP.TopExp import TopExp_Explorer  # noqa: E402
from OCP.TopoDS import TopoDS  # noqa: E402


def boxes(face, hole):
    p0 = K.origin(face)
    uv = []
    exp = TopExp_Explorer(hole, TopAbs_VERTEX)
    while exp.More():
        p = BRep_Tool.Pnt_s(TopoDS.Vertex_s(exp.Current()))
        uv.append((p.X() - p0[0], p.Y() - p0[1]))
        exp.Next()
    a = np.array(uv)
    return float(a[:, 0].min()), float(a[:, 0].max()), \
        float(a[:, 1].min()), float(a[:, 1].max())


def main():
    face = K.face288()
    outer, holes = K.wires_of(face)
    cuts = [(a, p) for p, a in rp.REF_ORDER]
    print("reference cuts: %s" % ["%s%.1f" % (a, p) for a, p in cuts])
    print("%-4s %14s %8s %8s  %s"
          % ("hid", "u range", "v range", "own?", "crossed by"))
    own_n = cross_n = dead_n = 0
    for i, hole in enumerate(holes):
        u0, u1, v0, v1 = boxes(face, hole)
        if u1 - u0 < 1e-6 and v1 - v0 < 1e-6:
            print("%-4d %14s %8.1f %8s  degenerate, no area"
                  % (i, "u %.1f" % u0, v0, "-"))
            continue
        cu, cv = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
        own = [c for c in cuts if (c[0] == "V" and abs(c[1] - cu) <= 0.3)
               or (c[0] == "H" and abs(c[1] - cv) <= 0.3)]
        through = [c for c in cuts
                   if (c[0] == "V" and u0 + 0.05 < c[1] < u1 - 0.05)
                   or (c[0] == "H" and v0 + 0.05 < c[1] < v1 - 0.05)]
        tag = ("own" if own else "") + ("|" if own and through else "")
        tag += "" if own else ("crossed" if through else "NONE")
        if own:
            own_n += 1
        elif through:
            cross_n += 1
        else:
            dead_n += 1
        print("%-4d %6.1f-%-7.1f %5.1f-%-5.1f %8s  %s"
              % (i, u0, u1, v0, v1, tag,
                 " ".join("%s%.1f" % c for c in through) or "-"))
    print("\nown cut %d, crossed only %d, untouched %d" % (own_n, cross_n, dead_n))


if __name__ == "__main__":
    main()
