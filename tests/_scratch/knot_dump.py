"""Dump the natural UV domain and the interior knots of a face's own surface.

    python tests/_scratch/knot_dump.py [def] [face ...]

tree_root.py shows that the u direction of every checked face does *not* split
at 0.5 -- the nearest boundary sits 0.009-0.013 away -- while v splits exactly
at 0.5.  SnapToKnots' window is span/10000, so a 0.009 offset is what you get
when the span is ~92 and the midpoint snaps onto an interior knot.  This prints
the domain and knots to see whether that reading holds.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAbs import GeomAbs_BSplineSurface

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 24, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

for n in WANT:
    surf = faces[n - 1][0]
    if surf.GetType() != GeomAbs_BSplineSurface:
        print("face %d: type %s, not a BSpline" % (n, surf.GetType()))
        continue
    b = surf.Surface().Surface()
    print("=" * 72)
    print("face %d  udeg %d vdeg %d  nupoles %d nvpoles %d  periodic u%d v%d"
          % (n, b.UDegree(), b.VDegree(), b.NbUPoles(), b.NbVPoles(),
             b.IsUPeriodic(), b.IsVPeriodic()))
    for axis, iu in (("u", True), ("v", False)):
        deg = b.UDegree() if iu else b.VDegree()
        nk = b.NbUKnots() if iu else b.NbVKnots()
        ks, ms = [], []
        for i in range(1, nk + 1):
            ks.append(b.UKnot(i) if iu else b.VKnot(i))
            ms.append(b.UMultiplicity(i) if iu else b.VMultiplicity(i))
        span = ks[-1] - ks[0]
        print("  %s: %d knots  span %.6f  flat  %s" % (axis, nk, span,
              "(" + ks[0].ToString()[:1] + "1)" if False else ""))
        print("     knots " + " ".join("%.6f" % k for k in ks))
        print("     mult  " + " ".join("%d" % m for m in ms))
        print("     domain [%.6f, %.6f]  span/1e4 = %.6f" % (ks[0], ks[-1], span / 1e4))
