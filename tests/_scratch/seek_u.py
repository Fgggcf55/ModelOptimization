"""Which way does face 288's paving frame point?

The loader projects onto the plane's own frame (`_paving_axes`), so u is the
plane's XDirection.  Synthetic plates all cut the low-u hole first; face 288 cuts
V382 first, its largest x.  If XDirection runs against world x, those are the same
rule.  Read the frame, do not guess it.

    python tests/_scratch/seek_u.py
"""
import sys

sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np  # noqa: E402
from OCP.STEPControl import STEPControl_Reader  # noqa: E402

from forgebridge import cad_cells as cc  # noqa: E402

P04 = "D:/moi_capture/p04.stp"


def main():
    reader = STEPControl_Reader()
    reader.ReadFile(P04)
    reader.TransferRoots()
    entries, edges = cc._faces(reader.OneShape(), tolerant=True)
    surf = entries[288][0]
    xu, yv, origin = cc._paving_axes(surf)
    print("face 288 plane frame")
    print("  origin   %s" % np.round(origin, 3))
    print("  u = XDir %s" % np.round(xu, 3))
    print("  v = YDir %s" % np.round(yv, 3))
    print("  ur.x %+.3f  -> u runs %s world x" % (xu[0], "with" if xu[0] > 0 else "AGAINST"))
    # and where the reference's two first cuts land in that frame
    for label, p in (("x=382, y=56", [382.0, 56.0, origin[2]]),
                     ("x=344.5, y=15", [344.5, 15.0, origin[2]]),
                     ("x=390.5, y=20", [390.5, 20.0, origin[2]])):
        uv = cc._plane_uv(surf, np.array([p]))[0]
        print("  %-16s -> u %8.3f  v %8.3f" % (label, uv[0], uv[1]))


if __name__ == "__main__":
    main()
