"""诊断 t17 四孔案例：_cell_border / _bridge 的对齐。"""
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


orig_border = mesh_edit._cell_border
orig_fill = mesh_edit._frame_fill


def border(quads):
    counts = {}
    for quad in quads:
        for k in range(4):
            a, b = int(quad[k]), int(quad[(k + 1) % 4])
            key = (a, b) if a < b else (b, a)
            counts[key] = counts.get(key, 0) + 1
    once = [e for e, used in counts.items() if used == 1]
    twice = [e for e, used in counts.items() if used == 2]
    loops = mesh_edit._loops(once)
    print(f"    quads={len(quads)} unique-border={len(once)} shared={len(twice)} loops={[len(l) for l in loops]}")
    print(f"    shared edges: {twice}")
    out = orig_border(quads)
    print(f"    picked loop len={len(out) if out else None}")
    return out


def fill(collar, rectangle, uv, eps):
    print(f"    fill: collar={len(collar)} inner={len(rectangle)}")
    print(f"    collar={[tuple(np.round(uv[v], 4)) for v in collar[:6]]} ...")
    print(f"    inner ={[tuple(np.round(uv[v], 4)) for v in rectangle]}")
    out = orig_fill(collar, rectangle, uv, eps)
    print(f"    ring={len(out)}")
    cands = (np.asarray(collar), np.asarray(rectangle))
    # 未闭合边检查：只在 collar/inner 这一圈里
    print(f"    area collar={mesh_edit._signed_area(collar, uv):.6f} "
          f"inner={mesh_edit._signed_area(rectangle, uv):.6f}")
    return out


mesh_edit._cell_border = border
mesh_edit._frame_fill = fill

for name, holes, origin, half in (
        ("two", [(2, 2), (5, 5)], [.045, .045, 0], [.030, .030]),
        ("four", [(1, 1), (6, 1), (1, 6), (6, 6)], [.04, .04, 0], [.033, .033])):
    print("=" * 72)
    print(name)
    pos, tri = grid_part(holes)
    spec = {"origin": origin, "normal": [0, 0, 1], "u": [1, 0, 0],
            "half": half, "thickness": 1e-4}
    try:
        out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    except mesh_edit.MeshEditError as exc:
        print("  ERROR", exc)
        continue
    print("  report:", {k: report[k] for k in
                        ('holes', 'rectangles', 'rim_points', 'inner_faces',
                         'outer_faces', 'patch_faces', 'dropped_faces', 'flipped_faces')})
    print("  boundary:", mesh_edit._boundary(faces))

    # 列出开放边位置
    edges = {}
    for a, b, c in faces:
        for i, j in ((a, b), (b, c), (c, a)):
            k = (int(min(i, j)), int(max(i, j)))
            edges[k] = edges.get(k, 0) + 1
    openers = [(a, b) for (a, b), n in edges.items() if n == 1]
    print("  open:", len(openers))
    for a, b in openers[:20]:
        print("    ", tuple(np.round(out[a], 4)), "->", tuple(np.round(out[b], 4)), "len",
              round(float(np.linalg.norm(out[a] - out[b])) * 1000, 3), "mm")
    bad = [(a, b) for (a, b), n in edges.items() if n > 2]
    print("  nonmanifold:", len(bad))
    for a, b in bad[:8]:
        print("    ", tuple(np.round(out[a], 4)), "->", tuple(np.round(out[b], 4)), "used",
              edges[(a, b)])
