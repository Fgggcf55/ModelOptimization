"""Per-face u/v span counts -- which +0x438 threshold a face actually gets.

Section 129: IwSurfaceCache's constructor sets +0x438 (the net-span gate that
decides whether SubdivideByBlock runs) to 30.0; CreateFaceTessCache overwrites it
with 60.0 *only* when the surface has fewer than 3 spans in BOTH directions.
Section 128.3 assumed 60.0 for the plates, which made the block grid look
impossible there.  This probe prints the real span counts so the assumption can
be checked instead of guessed.

    python tests/_scratch/face_spans.py [def] [face-to-dump-knots]
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app")
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAbs import GeomAbs_BSplineSurface

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
DUMP = int(sys.argv[2]) if len(sys.argv) > 2 else 0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)

for i, f in enumerate(faces, 1):
    ba = f[0]
    if not hasattr(ba, "GetType"):
        print("face %2d  <%s>  plane/analytic" % (i, type(ba).__name__))
        continue
    t = ba.GetType()
    if t != GeomAbs_BSplineSurface:
        print("face %2d  %s" % (i, t))
        continue
    bs = ba.BSpline()
    um, vm = list(bs.UMultiplicities()), list(bs.VMultiplicities())
    udeg, vdeg = bs.UDegree(), bs.VDegree()
    us, vs = sum(um) - len(um) - udeg, sum(vm) - len(vm) - vdeg
    gate = "60.0" if (us < 3 and vs < 3) else "30.0"
    print("face %2d  u:%3d spans (deg %d, %2d knots)  v:%3d spans (deg %d, %2d knots)"
          "  +0x438 = %s" % (i, us, udeg, len(um), vs, vdeg, len(vm), gate))
    if i == DUMP:
        print("   U  =", [round(x, 5) for x in bs.UKnots()])
        print("   UM =", um)
        print("   V  =", [round(x, 5) for x in bs.VKnots()])
        print("   VM =", vm)
