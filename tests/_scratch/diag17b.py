"""定位 used=4 的边分别属于哪些面。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np

from forgebridge import mesh_edit

CELL = 0.01
COUNT = 8


def grid_part(holes):
    xs = np.linspace(0, CELL * COUNT, COUNT + 1)
    grid = np.array([[x, y, 0.] for y in xs for x in xs])
    faces = []
    for row in range(COUNT):
        for col in range(COUNT):
            if (row, col) in holes:
                continue
            a = row * (COUNT + 1) + col
            b, c, d = a + 1, a + COUNT + 2, a + COUNT + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    return grid, np.asarray(faces, dtype=np.int64)


pos, tri = grid_part([(1, 1), (6, 1), (1, 6), (6, 6)])
print("before boundary:", mesh_edit._boundary(tri))

spec = {"origin": [.04, .04, 0], "normal": [0, 0, 1], "u": [1, 0, 0],
        "half": [.033, .033], "thickness": 1e-4}
out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
print("report:", {k: report[k] for k in ('holes', 'rectangles', 'rim_points', 'inner_faces',
                                         'outer_faces', 'patch_faces', 'flipped_faces')})
print("after boundary:", mesh_edit._boundary(faces))

npatch = report['patch_faces']
start = len(faces) - npatch
print("patch faces:", npatch, "start", start)

target = None
for pair in (((0.07, 0.07), (0.073, 0.073)),):
    ids = []
    for p in pair:
        ids.append(int(np.flatnonzero((np.abs(out - np.array([p[0], p[1], 0.0])).max(axis=1) < 1e-9))[0]))
    print("ids", ids)
    for k, f in enumerate(faces):
        s = {int(v) for v in f}
        if set(ids) <= s:
            print(("  PATCH " if k >= start else "  base  "), k, tuple(int(v) for v in f),
                  [tuple(np.round(out[v], 4)) for v in f])
