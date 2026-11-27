"""真实件：外圈点数、边界闭合、零面积三角形，以及外圈三角形的形状。"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fblib as fb

sys.path.insert(0, str(fb.APP / "app"))
import numpy as np
from forgebridge import mesh_edit

ROOT = Path(r"E:/Temp/plate17")
pos, tri, _m, _e, _n = mesh_edit.read_part(ROOT / "part.glb")

spec = {"origin": [0.0, 0.0, 0.005], "normal": [0, 0, -1], "u": [0, 1, 0],
        "half": [0.012, 0.012], "thickness": 1.8e-4}

out, faces, report = mesh_edit.rect_patch(pos, tri, spec)
a, b, c = out[faces[:, 0]], out[faces[:, 1]], out[faces[:, 2]]
ar = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1)
print({k: report[k] for k in ("holes", "rectangles", "rim_points_before", "rim_points",
                              "inner_faces", "outer_faces", "patch_faces",
                              "dropped_faces", "gap_vertices")})
print("zero-area", int((ar <= 1e-16).sum()), "min %.3e" % ar.min(),
      "| boundary", mesh_edit._boundary(faces))

# the collar triangles: how long are their longest edges, and do they form fans?
ring = faces[len(faces) - report["outer_faces"]:]
edges = []
for t in ring:
    p = out[t]
    for k in range(3):
        edges.append(float(np.linalg.norm(p[k] - p[(k + 1) % 3])))
edges = np.asarray(edges)
print("collar triangles", len(ring), "edge length  min %.2f  median %.2f  max %.2f mm"
      % (edges.min() * 1e3, np.median(edges) * 1e3, edges.max() * 1e3))
long = int((edges > 0.02).sum())
print("edges over 20 mm:", long, "of", len(edges))
