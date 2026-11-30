"""Is the cut at an arc's *parameter* midpoint, or at its polyline apex?

Sections 21 and 35 both take the cut from the arc's parameter midpoint (the
"true" point from BRepAdaptor_Curve).  The lower row of 288 says that is 0.5 to
6.5 mm off the reference: ring 4's apex is 166 while the reference cuts 164.5.
MoI works on the discretised polyface, so the natural alternative is the
sampled vertex where the arc actually turns over -- the one whose tangent is
horizontal.  This prints both, side by side, for every arc of every ring.

    python tests/_scratch/apex.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402

import arc_recursion as ar  # noqa: E402
from cut_model import HORIZONTALS, VERTICALS  # noqa: E402

WANT_U = sorted(u for u, _, _ in VERTICALS)


def near(v, want, tol=0.06):
    return any(abs(v - w) < tol for w in want)


def main():
    region = ar.load(288)
    print("%-4s %-5s %10s %10s %10s  %s" %
          ("ring", "kind", "param-mid", "poly-apex", "delta", "in reference?"))
    hits_p = hits_a = 0
    for ri, ring in enumerate(region):
        p = ring["pts"]
        if ri == 0:
            continue
        for i, j, e, span, cuttable in ar.runs(ring):
            if not cuttable or e.get("line"):
                continue
            one = float(e["mid"][0])
            seg = p[i:j + 1] if j >= i else np.vstack([p[i:], p[:j + 1]])
            # the apex of a left/right turning arc is the vertex farthest from
            # the chord, i.e. the one whose two neighbours sit on one side
            k = int(np.argmax(np.abs(seg[:, 0] - 0.5 * (seg[0, 0] + seg[-1, 0]))
                              + np.abs(seg[:, 1] - 0.5 * (seg[0, 1] + seg[-1, 1]))))
            apex = float(seg[k, 0])
            hits_p += near(one, WANT_U)
            hits_a += near(apex, WANT_U)
            print("%-4d %-5s %10.3f %10.3f %10.3f  %s / %s" %
                  (ri, "arc", one, apex, apex - one,
                   "yes" if near(one, WANT_U) else "no ",
                   "yes" if near(apex, WANT_U) else "no "))
    print("\narc param-midpoints landing on a reference u: %d" % hits_p)
    print("arc polyline apexes landing on a reference u: %d" % hits_a)
    print("reference u: %s" % [round(w, 1) for w in WANT_U])


if __name__ == "__main__":
    main()
