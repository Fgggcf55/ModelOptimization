"""T15 - manual mesh surgery (delete vertices / edges / everything crossing a rectangle).

Builds a small grid part with a hole, then edits it through the shipped module and
re-reads the GLB to prove the result is a real mesh.
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fblib as fb  # noqa: E402

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np  # noqa: E402

from forgebridge import mesh_edit  # noqa: E402
from forgebridge.glb import Scene  # noqa: E402

S = fb.Suite("t15", "手工编辑网格（删点 / 删线 / 矩形穿越）")

CELL = 0.01
COUNT = 6
HOLE = (2, 2)


def build(path):
    """A 6x6 grid of 1 cm cells in z=0 with one missing quad."""
    xs = np.linspace(0, CELL * COUNT, COUNT + 1)
    grid = np.array([[x, y, 0.0] for y in xs for x in xs])
    faces = []
    for row in range(COUNT):
        for col in range(COUNT):
            if (row, col) == HOLE:
                continue
            a = row * (COUNT + 1) + col
            b, c, d = a + 1, a + COUNT + 2, a + COUNT + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    tri = np.asarray(faces, dtype=np.int64)
    positions, normals, indices = mesh_edit._split_normals(grid, tri)
    mesh_edit._write_glb(path, positions, normals, indices.ravel(), None, {}, "grid")
    return grid, tri


def vertex_at(pos, x, y):
    return int(np.argmin(np.linalg.norm(pos - np.array([x, y, 0.]), axis=1)))


def main():
    root, _home = fb.fresh_run("t15-edit")
    part = root / "grid.glb"
    grid, tri = build(part)
    pos, faces, material, extras, name = mesh_edit.read_part(part)
    S.eq("read.faces", len(faces), len(tri))
    S.eq("read.name", name, "grid")
    S.eq("read.open_edges", mesh_edit._boundary(faces)[0], 28)

    # 1. delete one corner vertex: its incident triangles go away
    corner = vertex_at(pos, 0.0, 0.0)
    report = mesh_edit.edit_part(part, {"delete_vertices": [corner]}, root / "v.glb")
    S.eq("vertex.removed_faces", report["removed_faces"], 2)
    S.eq("vertex.faces_left", report["faces"], len(tri) - 2)
    scene = Scene(root / "v.glb")
    S.eq("vertex.glb_triangles", scene.summary()["triangles"], report["faces"])
    scene.close()

    # 2. delete one interior edge: both adjacent triangles go away
    a = vertex_at(pos, 2 * CELL, CELL)
    b = vertex_at(pos, 2 * CELL, 2 * CELL)
    report = mesh_edit.edit_part(part, {"delete_edges": [[a, b]]}, root / "e.glb")
    S.eq("edge.removed_faces", report["removed_faces"], 2)
    S.eq("edge.open_edges_grew", report["open_edges_after"] > report["open_edges_before"], True)

    # 3. everything crossing a rectangle around the hole
    spec = {"origin": [3 * CELL - CELL / 2, 3 * CELL - CELL / 2, 0.0],
            "normal": [0, 0, 1], "half": [CELL * 1.1, CELL * 1.1], "thickness": 1e-4}
    report = mesh_edit.edit_part(part, {"delete_crossing_edges": spec}, root / "r.glb")
    S.check("rect.found_edges", report["crossing_edges"] > 0, report["crossing_edges"])
    S.check("rect.removed_faces", report["removed_faces"] > 0, report["removed_faces"])
    S.check("rect.left_geometry", 0 < report["faces"] < len(tri), report["faces"])
    scene = Scene(root / "r.glb")
    S.eq("rect.glb_triangles", scene.summary()["triangles"], report["faces"])
    scene.close()

    # 3b. a rim line (one adjacent triangle) is kept, nothing is deleted
    p0 = vertex_at(pos, 0.0, 2 * CELL)
    p1 = vertex_at(pos, 0.0, 3 * CELL)
    report = mesh_edit.edit_part(part, {"delete_edges": [[p0, p1]]}, root / "b.glb")
    S.eq("boundary.removed_faces", report["removed_faces"], 0)
    S.eq("boundary.kept_edges", report["kept_edges"], 1)
    S.eq("boundary.faces_unchanged", report["faces"], len(tri))

    # 4. refusing to delete the whole part
    every = list(range(len(pos)))
    refused = False
    try:
        mesh_edit.edit_part(part, {"delete_vertices": every}, root / "x.glb")
    except mesh_edit.MeshEditError:
        refused = True
    S.check("guard.rejects_empty_result", refused)
    S.check("guard.no_partial_file", not (root / "x.glb").exists())

    # 5. rectangle misses everything -> unchanged copy
    far = {"origin": [100.0, 100.0, 0.0], "normal": [0, 0, 1], "half": [1.0, 1.0]}
    report = mesh_edit.edit_part(part, {"delete_crossing_edges": far}, root / "none.glb")
    S.eq("rect.no_hits_removed", report["removed_faces"], 0)
    S.eq("rect.no_hits_faces", report["faces"], len(tri))
    return S.finish()


if __name__ == "__main__":
    fb.main_guard(main)
