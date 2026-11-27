"""诊断：封闭薄板夹具 + 修好的 fan/bridge。"""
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


def slab(holes, depth=0.004):
    """同一张栅格，加一层底和一圈侧墙：封闭体，孔洞真的通下去。"""
    top, faces = grid_part(holes)
    n = len(top)
    bottom = top.copy()
    bottom[:, 2] = -depth
    pos = np.concatenate((top, bottom))
    walls = []
    for a, b in mesh_edit._subset_border(faces):
        a, b = int(a), int(b)
        walls.append((a, b, b + n))
        walls.append((a, b + n, a + n))
    tri = np.concatenate((faces, faces[:, ::-1] + n,
                          np.asarray(walls, dtype=np.int64).reshape(-1, 3)))
    return pos, tri


for name, holes, origin, half in (
        ("two", [(2, 2), (5, 5)], [.045, .045, 0], [.030, .030]),
        ("four", [(1, 1), (6, 1), (1, 6), (6, 6)], [.04, .04, 0], [.033, .033])):
    pos, tri = slab(holes)
    print("=" * 70)
    print(name, "before:", mesh_edit._boundary(tri))
    spec = {"origin": origin, "normal": [0, 0, 1], "u": [1, 0, 0],
            "half": half, "thickness": 1e-4}
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    print("  report:", {k: report[k] for k in ('holes', 'rectangles', 'rim_points',
                                              'inner_faces', 'outer_faces',
                                              'patch_faces', 'dropped_faces',
                                              'flipped_faces')})
    print("  after:", mesh_edit._boundary(faces),
          "expect open 0, nonmanifold 0")

    edges = {}
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            k = (int(min(i, j)), int(max(i, j)))
            edges[k] = edges.get(k, 0) + 1
    for label, bad in (("open", [e for e, n in edges.items() if n == 1]),
                       ("nonmanifold", [e for e, n in edges.items() if n > 2])):
        print(f"  {label}: {len(bad)}")
        for a, b in bad[:6]:
            print("    ", tuple(np.round(out[a], 4)), "->", tuple(np.round(out[b], 4)),
                  "used", edges[(a, b)])
