"""Scratch: ring composition of each merged piece on one multi-hole plane."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

import numpy as np
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS

from forgebridge import cad_cells, polygon_merge

src = sys.argv[1]
target = int(sys.argv[2])

reader = STEPControl_Reader()
reader.ReadFile(src)
reader.TransferRoots()
shape = reader.OneShape()
faces = []
it = TopExp_Explorer(shape, TopAbs_FACE)
while it.More():
    faces.append(TopoDS.Face_s(it.Current()))
    it.Next()

entries, edges = cad_cells._faces(shape)
surf, bounds, reverse, loops, sides = entries[target]
keys = [k for loop in loops for k, _ in loop]
samples = {k: cad_cells._edge_samples(edges.FindKey(k), 4) for k in keys}
normal = np.array(surf.Axis().Direction().Coord()) * (-1 if reverse else 1)
pos, tri, nrm = cad_cells._plane_mesh(surf, reverse, loops, samples)
uv_frame = np.array([np.array(surf.XAxis().Direction().Coord()),
                     np.cross(np.array(surf.Axis().Direction().Coord()),
                              np.array(surf.XAxis().Direction().Coord()))])
result = polygon_merge.merge(
    pos, nrm, tri, np.tile(normal, (len(tri), 1)),
    {'surface_rounding_bound': 0.0}, cad_axes=uv_frame)

ring_v = {}
for i, loop in enumerate(loops):
    pts = [samples[k][::-1] if inv else samples[k] for k, inv in loop]
    ring_v[i] = set(tuple(np.round(p, 6)) for chunk in pts for p in chunk)
origin = np.array([pos[v] for v in tri[:, 0]])
print('loops %d  tris %d  pieces %d' % (len(loops), len(tri), len(result.polygons.offsets) - 1))
for k, poly in enumerate(result.polygons):
    pts = np.asarray(poly)
    keys = set(tuple(np.round(p, 6)) for p in pos[pts])
    hit = [i for i, s in ring_v.items() if keys & s]
    uv = (pos[pts] - origin[0]) @ uv_frame.T
    print('  piece %2d  sides=%-4d loops_hit=%s  uv_span=%.1fx%.1f' % (
        k, len(pts), hit, np.ptp(uv[:, 0]), np.ptp(uv[:, 1])))
