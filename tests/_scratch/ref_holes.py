"""Which openings sit wholly inside one reference cell?  (A cell that holds one
has two rings, so 'stop when no opening is left' would have stopped earlier.)"""
import sys
import numpy as np
sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
from cut_model import face_loops, reference_cells

surf, (outer, holes, frame) = face_loops(288)
cells = [(q[:, 0].min(), q[:, 0].max(), q[:, 1].min(), q[:, 1].max()) for q in reference_cells()]
print("%3s %8s %8s %8s %8s  %s" % ("#", "u0", "u1", "v0", "v1", "cell"))
inside = 0
for i, h in enumerate(holes):
    u0, u1, v0, v1 = h[:, 0].min(), h[:, 0].max(), h[:, 1].min(), h[:, 1].max()
    hit = [(j, c) for j, c in enumerate(cells)
           if c[0] - 1e-6 <= u0 and u1 <= c[1] + 1e-6 and c[2] - 1e-6 <= v0 and v1 <= c[3] + 1e-6]
    if hit:
        inside += 1
        j, c = hit[0]
        print("%3d %8.2f %8.2f %8.2f %8.2f  cell %d  u %.1f..%.1f v %.1f..%.1f"
              % (i, u0, u1, v0, v1, j, c[0], c[1], c[2], c[3]))
print("openings wholly inside a cell: %d of %d" % (inside, len(holes)))
