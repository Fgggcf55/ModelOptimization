"""Which shells does the band weld together?

Round 161: with the real welded source, the band mesh at 12 degrees fails on
sheets 2 vs 4 -- our rebuild joins two pieces the source keeps apart.  This prints
each component of both meshes (triangle count, area, bounding box) so the merged
pair can be recognised, then the source's own shells are printed for comparison.

    FB_STRAIGHT_BAND=1 FB_STRIP_TRIM=1 FB_SKIP_CONNECTIVITY=1 python tests/_scratch/_sheets.py
"""
import base64
import io
import sys
import tempfile
import zlib
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BinTools import BinTools, BinTools_FormatVersion_CURRENT
from OCP.XCAFDoc import XCAFDoc_ShapeTool

from forgebridge import cad_cells as C, cad_source
from forgebridge.glb import Scene
from forgebridge.simplification import _components

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")


def shells(points, triangles, name):
    key = np.round(np.asarray(points, float) * 1e7).astype(np.int64)
    welded, ids = np.unique(key, axis=0, return_inverse=True)
    faces = np.asarray(ids).reshape(-1)[np.asarray(triangles, np.int64)]
    groups = _components(faces, len(welded))
    labels = np.zeros(len(faces), np.int64)
    for number, rows in enumerate(groups):
        labels[rows] = number
    corners = points[triangles]
    area = 0.5 * np.linalg.norm(
        np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]), axis=1)
    total = area.sum()
    print("%s: %d triangles, %d shells" % (name, len(faces), labels.max() + 1))
    for label in range(labels.max() + 1):
        mask = labels == label
        block = corners[mask].reshape(-1, 3)
        span = np.ptp(block, axis=0) * 1000.0
        print("   shell %d: %5d tris  %6.2f m2 (%5.1f%%)  bbox %s mm"
              % (label, int(mask.sum()), area[mask].sum(),
                 100 * area[mask].sum() / total, np.round(span, 0).tolist()))


tmp = Path(tempfile.mkdtemp(prefix="sheets-", dir="tests/_scratch"))
glb = tmp / "part.glb"
base = cad_source.baseline(STORE / "9.xbf", glb, None, lambda *a, **k: None)
scene = Scene(glb)
primitive = scene.data["meshes"][0]["primitives"][0]
source = np.asarray(scene.accessor(primitive["attributes"]["POSITION"]), float).copy()
triangles = (np.asarray(scene.accessor(primitive["indices"]), np.int64).ravel()
             // 3).reshape(-1, 3)
scene.close()
shells(source, triangles, "source")

_, label = cad_source.read_definition(STORE / "9.xbf")
shape = XCAFDoc_ShapeTool.GetShape_s(label)
stream = io.BytesIO()
BinTools.Write_s(shape, stream, False, False, BinTools_FormatVersion_CURRENT)
encoded = base64.b64encode(zlib.compress(stream.getvalue())).decode("ascii")
result = C.tessellate(encoded, source, triangles, 1.0, (12.0, 0.0, 35.0))
shells(np.asarray(result[0], float), np.asarray(result[1], np.int64), "rebuild")
