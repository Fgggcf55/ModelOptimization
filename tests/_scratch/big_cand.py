"""Try three candidates for the third panel of the big-part figure."""
import sys

import numpy as np

sys.path.insert(0, 'tests/_scratch')
import big_render as B

pos, nor = B.load_glb(B.GLB)
light = B.norm(np.array([-0.45, -0.55, 0.70]) + 0.45 * B.norm(np.array([0.55, -0.25, 0.35])))
W, H = 560, 500

cands = []

# a) transverse section at station z = 80, looking forward along +Z
m = np.abs(pos[:, 2] - 80.0) < 1.2
cands.append(('section', pos[m], nor[m], (0, 0, 1), np.array([0., 1., 0.])))

# b) bow close-up, 3/4, to show the tessellation
m = (pos[:, 2] < 22) & (pos[:, 1] < 26)
cands.append(('bow', pos[m], nor[m], (-0.9, -0.7, 0.4), np.array([0., 1., 0.])))

# c) plan view from above
cands.append(('plan', pos, nor, (0, -1, 0), np.array([0., 0., 1.])))

for name, p, n, eye, up in cands:
    canvas = np.zeros((H, W, 3), np.uint8)
    canvas[:, :] = B.BG
    canvas[10:H - 10, 10:W - 10] = B.render(p, n, eye, up, (10, 10, W - 20, H - 20), light)
    B.frame(canvas, 10, 10, W - 20, H - 20)
    B.png(f'D:/moi_capture/_big/cand_{name}.png', canvas)
    print(name, len(p), flush=True)
