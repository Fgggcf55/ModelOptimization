"""Wireframe close-up of one end of the hull, ours above MoI.

    python tests/_scratch/tip_wire.py [bow|stern] [radius m] [tag]

Every earlier figure either shaded the part (which hides the topology under the
light) or drew the whole boat (where a 400 mm cell is two pixels).  This crops a
box around the extreme point and draws only the wires, both meshes through the
same camera and the same box, so the row of cells can be compared one for one.
"""
import sys
sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path

from render11 import OUT, draw_edges, project, raster, setup, triangles, view, write_png
from mesh_io import read_obj_smooth, read_glb_smooth

W, H = 620, 400
END = sys.argv[1] if len(sys.argv) > 1 else "bow"
RAD = float(sys.argv[2]) if len(sys.argv) > 2 else 0.6
TAG = sys.argv[3] if len(sys.argv) > 3 else "tip_" + END
OURS = Path("tests/_scratch/_out/h4_p90.glb")


def crop(p, t, centre, rad):
    keep = np.linalg.norm(p[t].mean(1) - centre, axis=1) < rad
    return p, t[keep]


def draw(p, n, t, cam, box, label):
    ss = 2
    Wp, Hp = W * ss, H * ss
    q = view(p, cam)
    x, y, z = project(q, box[0], box[1], box[2] * ss, Wp, Hp)
    zbuf = np.full((Hp, Wp), -1e30, np.float32)
    cbuf = np.empty((Hp, Wp, 3), np.float32)
    cbuf[:] = np.array([0.980, 0.984, 0.990], np.float32)
    # Paint the surface a flat pale tone so hidden wires stay hidden, then draw.
    raster(x, y, z, t, np.tile(np.array([0.905, 0.918, 0.940]), (len(t), 1)),
           Wp, Hp, zbuf, cbuf)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = np.sort(e, axis=1)
    key = e[:, 0].astype(np.int64) * len(p) + e[:, 1]
    _, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
    strong = (cnt == 1)[inv]
    p2 = np.stack([x, y, z], 1)
    draw_edges(p2, e, strong, Wp, Hp, zbuf, cbuf, -1, width=1)
    return cbuf.reshape(H, ss, W, ss, 3).mean(axis=(1, 3))


ps, _, ts = read_glb_smooth(OURS)
pv, nv, tv = read_obj_smooth("D:/moi_capture/_oracle/hull4_moi.obj")
axis = np.ptp(ps, axis=0)
k = int(np.argmax(axis))
end = ps[:, k].min() if END == "bow" else ps[:, k].max()

# Centre on the extreme point itself: the surface there is a stem, so the point
# is the tip of whatever face runs out at the end.
near = ps[np.abs(ps[:, k] - end) < 0.02]
centre = np.array([near[:, 0].mean(), near[:, 1].mean(), near[:, 2].mean()])

cam = setup(np.vstack([ps, pv]))
print("bbox x %.3f..%.3f  y %.3f..%.3f  z %.3f..%.3f"
      % (ps[:, 0].min(), ps[:, 0].max(), ps[:, 1].min(), ps[:, 1].max(),
         ps[:, 2].min(), ps[:, 2].max()))
print("end point", np.round(centre, 3), "axis", k)

qc = view(centre[None, :], cam)[0]
pc, tc = crop(ps, ts, centre, RAD)
pv2, tv2 = crop(pv, tv, centre, RAD)
print("ours %d tris  MoI %d tris" % (len(tc), len(tv2)))

box = (qc[0], qc[1], 0.96 * W / (2 * RAD))
rows = [draw(pc, None, tc, cam, box, "ours"), draw(pv2, None, tv2, cam, box, "MoI")]
gap = np.ones((8, W, 3), np.float32) * np.array([0.84, 0.86, 0.90], np.float32)
write_png(OUT / (TAG + ".png"), np.concatenate([rows[0], gap, rows[1]], axis=0))
print("wrote", OUT / (TAG + ".png"))
