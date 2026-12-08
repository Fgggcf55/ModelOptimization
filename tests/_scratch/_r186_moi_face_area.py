"""Round 186: MoI's own per-face area, from its OBJ and the owner binding.

The product's face 9 strip covers 0.351 m^2 while `_trim_mesh` gives 0.594 and the
face is 0.59-ish on the part.  Before calling one of them wrong, ask the oracle:
MoI's polygons are already filed to faces by `moi_owner.json`, so each face's area
is just the sum of its fanned polygons.

    python tests/_scratch/_r186_moi_face_area.py
"""
import json
from pathlib import Path

import numpy as np

OBJ = Path("D:/moi_capture/_oracle/hull4_moi.obj")
OWNER = Path("tests/_scratch/_out/moi_owner.json")
# MoI's OBJ is Z-up with y/z swapped relative to our frame (see deviation.py/uv_diff).
AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])

verts, polys = [], []
for line in OBJ.open(encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        verts.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        polys.append([int(token.split("/")[0]) - 1 for token in line.split()[1:]])
V = np.asarray(verts, float) @ AXES.T
owner = json.loads(OWNER.read_text(encoding="utf-8"))["owner"]

per = {}
for index, poly in enumerate(polys):
    face = owner[index] if index < len(owner) else -1
    if face < 0:
        continue
    P = V[np.asarray(poly, np.int64)]
    area = 0.5 * np.linalg.norm(
        np.cross(P[1:-1] - P[0], P[2:] - P[0]), axis=1).sum() / 1e6
    per[face] = per.get(face, 0.0) + area

total = 0.0
for face in sorted(per):
    total += per[face]
    print("face %2d  %8.4f m2" % (face + 1, per[face]))
print("total %.3f m2 (%d polygons)" % (total, len(polys)))
