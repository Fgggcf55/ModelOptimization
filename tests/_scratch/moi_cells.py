"""Dump MoI's planar cell rings in (X, Z) so the construction can be read off."""
import collections
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wire_diff import read, weld  # noqa: E402

PATH = sys.argv[1] if len(sys.argv) > 1 else "/d/moi_capture/batch_rerun/05_前插模块蜂窝板.obj"
AXIS = int(sys.argv[2]) if len(sys.argv) > 2 else 1

verts, faces = read(PATH)
verts, faces = weld(verts, faces)

# group faces on the planar level
plane = []
for i, f in enumerate(faces):
    p = verts[f]
    n = np.cross(p[1] - p[0], p[2] - p[0])
    ln = np.linalg.norm(n)
    if ln <= 1e-12 or abs(n[AXIS] / ln) < 0.98:
        continue
    plane.append(i)
level = float(np.median([verts[faces[i]][:, AXIS].mean() for i in plane]))

sel = []
for i in plane:
    p = verts[faces[i]]
    if abs(float(p[:, AXIS].mean()) - level) > 0.05:
        continue
    sel.append(i)
print("plane faces", len(sel), "level %.4f" % level)

rows = []
for i in sel:
    ring = list(faces[i])
    p = verts[ring]
    rows.append((p[:, 0].min(), p[:, 0].max(), p[:, 2].min(), p[:, 2].max(), len(ring), i))
rows.sort()
for r in rows[:6]:
    print("  X %9.3f..%9.3f  Z %9.3f..%9.3f  n=%d" % r[:5])
print("  ...")
for r in rows[-4:]:
    print("  X %9.3f..%9.3f  Z %9.3f..%9.3f  n=%d" % r[:5])

# pick the cell that contains a normal interior column
pick = min(rows, key=lambda r: abs(r[0] + 20.0))
print("\nchosen cell X %.3f..%.3f Z %.3f..%.3f n=%d" % pick[:5])
ring = list(faces[pick[5]])
p = verts[ring]
centre = p[:, [0, 2]].mean(0)
ang = np.arctan2(p[:, 2] - centre[1], p[:, 0] - centre[0])
order = np.argsort(ang)
print("ring in polar order:")
for k in order:
    print("   %10.4f %10.4f" % (p[k, 0], p[k, 2]))

# the same for the neighbour to the right
for r in rows:
    if abs(r[2] - pick[2]) < 1e-3 and abs(r[0] - pick[1]) < 1e-3:
        print("\nright neighbour X %.3f..%.3f Z %.3f..%.3f n=%d" % r[:5])
        q = verts[list(faces[r[5]])]
        c = q[:, [0, 2]].mean(0)
        o = np.argsort(np.arctan2(q[:, 2] - c[1], q[:, 0] - c[0]))
        for k in o:
            print("   %10.4f %10.4f" % (q[k, 0], q[k, 2]))
        break
