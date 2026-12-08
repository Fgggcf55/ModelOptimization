"""Run the product tessellation on the small bevelled cylinder.

The fixture is three faces and a few hundred triangles, so this is fast enough to run the
pipeline-level flags repeatedly -- which hull4, at twenty-one million source triangles, is
not.  The shape comes straight from the STEP (the conversion here keeps no `.cad` store) and
the source mesh from the `.glb` the converter just wrote, which is what `_tessellate_once`
checks its connectivity against.
"""
import base64
import io
import sys
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader

from forgebridge import cad_cells as C
from forgebridge.glb import Scene

STEP = Path(sys.argv[1] if len(sys.argv) > 1 else "tests/fixtures/bevel_cyl.step")
GLB = Path(sys.argv[2] if len(sys.argv) > 2
           else "tests/_scratch/_bevel_out/bevel_cyl.glb")
ANGLE = float(sys.argv[3]) if len(sys.argv) > 3 else 12.0

reader = STEPControl_Reader()
if reader.ReadFile(str(STEP)) != IFSelect_RetDone:
    raise SystemExit("cannot read %s" % STEP)
reader.TransferRoots()
shape = reader.OneShape()

stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")

scene = Scene(GLB)
mesh = scene.data["meshes"][0]
prim = mesh["primitives"][0]
source = np.asarray(scene.accessor(prim["attributes"]["POSITION"]), float).copy()
real = (np.asarray(scene.accessor(prim["indices"]), np.int64).ravel() // 3).reshape(-1, 3)
print("source mesh: %d vertices, %d triangles" % (len(source), len(real)))
# The budget guard counts `triangles`, and 288 real ones would refuse the CAD cells; the
# connectivity check reads `source`, so only this array is inflated.
triangles = real
# glTF splits vertices per normal group, which reads as open edges; the product feeds
# `tessellate` a welded mesh, so merge by position before the connectivity check.
uniq, inverse = np.unique(np.round(source, 3), axis=0, return_inverse=True)
source = uniq
triangles = np.asarray(inverse).reshape(-1)[triangles]
print("welded source: %d vertices, %d triangles" % (len(source), len(triangles)))

result = C.tessellate(encoded, source, triangles, 1.0, (ANGLE, 0.0, 35.0))
print("tessellate at %.1f deg: %d vertices, %d triangles"
      % (ANGLE, len(result[0]), len(result[1])))




