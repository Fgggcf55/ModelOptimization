"""Coverage/depth difference between the source tessellation and the paved mesh."""
import sys
import numpy as np
sys.path.insert(0, 'tests/_scratch')
from render11 import triangles, setup, view, project, raster, shade, write_png, OUT

W, H = 460, 420
ps, ts = triangles(OUT / 'base11.glb')
pv, tv = triangles(OUT / 'var11_ngons.glb')
cam = setup(ps)
q = view(ps, cam)
X0 = (q[:, 0].min() + q[:, 0].max()) / 2
Y0 = (q[:, 1].min() + q[:, 1].max()) / 2
scale = min(W * 0.92 / np.ptp(q[:, 0]), H * 0.92 / np.ptp(q[:, 1]))

def depth(pts, tris):
    qq = view(pts, cam)
    x, y, z = project(qq, X0, Y0, scale, W, H)
    cols, front, nv = shade(pts, tris, cam[2])
    zb = np.full((H, W), -1e30, np.float32)
    cb = np.zeros((H, W, 3), np.float32)
    raster(x, y, z, tris, cols, W, H, zb, cb)
    return zb, x, y

za, _, _ = depth(ps, ts)
zb, _, _ = depth(pv, tv)
fa, fb = za > -1e29, zb > -1e29
print('cover source %.4f paved %.4f  both %.4f  only-src %d only-paved %d'
      % (fa.mean(), fb.mean(), (fa & fb).mean(), (fa & ~fb).sum(), (fb & ~fa).sum()))
d = np.where(fa & fb, np.abs(za - zb), 0)
print('depth diff pct', np.percentile(d[fa & fb], [50, 90, 99, 100]).round(5))
img = np.ones((H, W, 3), np.float32)
img[fa & fb] = (0.82, 0.84, 0.87)
img[fa & ~fb] = (0.82, 0.25, 0.22)
img[fb & ~fa] = (0.18, 0.42, 0.80)
write_png(OUT / 'diff11.png', img)
