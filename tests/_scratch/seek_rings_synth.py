"""Is the plate's ring 1 always the hole MoI cuts first?

If it is, "first usable in array order" explains the synthetic plates as well,
and the position rule (low u first) was a coincidence of bound order.  Print each
ring with its box, in load order, for the three plates.

    python tests/_scratch/seek_rings_synth.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

from OCP.STEPControl import STEPControl_Writer, STEPControl_AsIs  # noqa: E402

import arc_recursion as ar  # noqa: E402
import synth_probe  # noqa: E402
from synth_order import CASES  # noqa: E402

OUT = "D:/moi_capture/_oracle/rings_%s.stp"


def main():
    for key in ("A", "C", "G"):
        pw, pd, holes = CASES[key]
        path = OUT % key
        writer = STEPControl_Writer()
        writer.Transfer(synth_probe.plate(holes, pw, pd), STEPControl_AsIs)
        writer.Write(path)
        region = ar.load(0, path=path, pick="most_loops")
        print("case %s  holes %s  -> %d rings" % (key, holes, len(region)))
        for k, ring in enumerate(region):
            pts = ring["pts"]
            print("   ring %d  %2d pts  u %7.2f..%7.2f  v %7.2f..%7.2f"
                  % (k, len(pts), pts[:, 0].min(), pts[:, 0].max(),
                     pts[:, 1].min(), pts[:, 1].max()))
        # the plate's frame: u is z, v is x, so the hole at (cx, cz) is at v=cx
        print("   first usable run sits on ring 1 above (outer is the largest)\n")


if __name__ == "__main__":
    main()
