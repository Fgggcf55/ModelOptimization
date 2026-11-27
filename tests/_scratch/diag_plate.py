"""复现 t16 拖动那个矩形（half=0.012, normal -Z），找零面积三角形。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))

import numpy as np

from forgebridge import mesh_edit

ROOT = Path(r"E:\Temp\plate17")
ROOT.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import t16_rect_hole as t16  # noqa: E402

step = ROOT / "plate.step"
if not step.exists():
    t16.plate_step(step)
    print("wrote", step)

glb = ROOT / "part.glb"
if not glb.exists():
    opened = fb.stage("load", step, ROOT / "draft")
    parts = [row for row in opened["tree"] if row["cad_faces"]]
    node = str(parts[0]["id"])
    saved = fb.stage("commit", opened["project"], glb, "--work", ROOT / "work",
                     request={"revision": opened["revision"],
                              "edits": {node: {"ratio": 0.6, "mode": "ngons"}},
                              "output_format": "GLB"})
    store = Path(saved["store"])
    row = next(r for r in saved["tree"] if str(r["id"]) == node)
    src = store / (row["variant"] + ".glb")
    print("committed", src)
    (ROOT / "part.glb").write_bytes(src.read_bytes())

pos, tri, _m, _e, _n = mesh_edit.read_part(ROOT / "part.glb")
print("part", pos.shape, tri.shape, mesh_edit._boundary(tri))

for spec in ({"origin": [0.0, 0.0, 0.005], "normal": [0, 0, -1], "u": [0, 1, 0],
              "half": [0.012, 0.012], "thickness": 1.8e-4},
             {"origin": [0.0, 0.0, 0.005], "normal": [0, 0, 1], "u": [1, 0, 0],
              "half": [0.013, 0.013], "thickness": 5e-4}):
    out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
    print("=" * 70)
    print({k: report[k] for k in report})
    print("boundary", mesh_edit._boundary(faces))
    a, b, c = out[faces[:, 0]], out[faces[:, 1]], out[faces[:, 2]]
    area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
    tiny = np.flatnonzero(area < 1e-14)
    print("zero-area faces:", len(tiny), " smallest:", np.sort(area)[:6])
    for k in tiny[:5]:
        print("   ", faces[k], [tuple(np.round(out[v], 6)) for v in faces[k]],
              "area", area[k])
    # 顶点法线为零的点
    used = np.zeros(len(out), dtype=bool)
    used[faces.ravel()] = True
    good = np.zeros(len(out), dtype=bool)
    good[faces[area >= 1e-14].ravel()] = True
    orphan = np.flatnonzero(used & ~good)
    print("vertices with no decent face:", len(orphan), orphan[:10])
    for v in orphan[:5]:
        print("    at", np.round(out[v], 6))

print("### 关掉外圈塌稀，单独看裁剪是否已经产生零面积三角形")
mesh_edit.COLLAR_POINTS = 100000
out2, faces2, report2 = mesh_edit.rect_patch(pos, tri, {"origin": [0.0, 0.0, 0.005],
                                                       "normal": [0, 0, -1], "u": [0, 1, 0],
                                                       "half": [0.012, 0.012],
                                                       "thickness": 1.8e-4})
print({k: report2[k] for k in ('dropped_faces', 'patch_faces', 'outer_faces', 'gap_vertices')})
print("boundary", mesh_edit._boundary(faces2))
a, b, c = out2[faces2[:, 0]], out2[faces2[:, 1]], out2[faces2[:, 2]]
ar = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
print("zero-area faces:", int((ar < 1e-14).sum()))
