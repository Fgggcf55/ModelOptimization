"""Dump what the connectivity gate actually receives, and compare its shells.

Rounds 161/162 went back and forth because a direct harness call and the product
chain reported different shell counts for the same part.  This patches
`_connectivity_agrees` for one run of `simplify_glb`, saves both meshes, and prints
their shells -- so the comparison is made on exactly the arrays the gate saw.

    FB_STRAIGHT_BAND=1 python tests/_scratch/_conn_dump.py
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np

from forgebridge import cad_cells as C, cad_source
from forgebridge.simplification import _components, simplify_glb
from forgebridge.surface_settings import surface_settings

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
tmp = Path(tempfile.mkdtemp(prefix="conn-", dir="tests/_scratch"))
glb = tmp / "part.glb"
base = cad_source.baseline(STORE / "9.xbf", glb, None, lambda *a, **k: None)
policy = surface_settings(dict(angle_deg=12.0, small_mm=0.0, rough_deg=35.0))

captured = []
original = C._connectivity_agrees


def spy(source, triangles, p, t, angle=12.0):
    captured.append((np.asarray(source, float).copy(), np.asarray(triangles, np.int64).copy(),
                     np.asarray(p, float).copy(), np.asarray(t, np.int64).copy()))
    verdict = original(source, triangles, p, t, angle)
    mine, theirs = C._mesh_stats(p, t), C._mesh_stats(source, triangles)
    print("[gate] %s | mine open %d nonman %d comps %d | src open %d nonman %d comps %d"
          % (verdict, mine["open"], mine["nonmanifold"], mine["components"],
             theirs["open"], theirs["nonmanifold"], theirs["components"]))
    return verdict


C._connectivity_agrees = spy
report = simplify_glb(glb, 0.9, lambda *a, **k: None, cad_surfaces=base["surfaces"],
                      default_policy=policy)
C._connectivity_agrees = original
print("method %s  tris %d  attempts %d" % (report["method"], report["output_triangles"],
                                           len(captured)))


def shells(points, triangles, name):
    key = np.round(np.asarray(points, float) * 1e7).astype(np.int64)
    welded, ids = np.unique(key, axis=0, return_inverse=True)
    faces = np.asarray(ids).reshape(-1)[np.asarray(triangles, np.int64)]
    groups = _components(faces, len(welded))
    print("%-8s %6d tris %6d verts  %2d shells" % (name, len(faces), len(welded), len(groups)))
    for number, rows in enumerate(groups):
        block = np.asarray(points, float)[triangles[rows]]
        print("   shell %d: %5d tris  bbox %s mm" % (
            number, len(rows), np.round(np.ptp(block.reshape(-1, 3), axis=0) * 1000, 0).tolist()))


for attempt, (source, triangles, p, t) in enumerate(captured):
    print("-- attempt %d" % attempt)
    shells(source, triangles, "source")
    shells(p, t, "rebuild")
