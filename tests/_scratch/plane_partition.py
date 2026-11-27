"""Scratch: how the planar merge partitions one multi-hole plane."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

import numpy as np
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_REVERSED
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane

from forgebridge import cad_cells, polygon_merge

src = sys.argv[1]
wanted = set(int(v) for v in sys.argv[2].split(',')) if len(sys.argv) > 2 else None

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
for index, (surf, bounds, reverse, loops, sides) in enumerate(entries):
    if sides:
        continue
    if wanted and index not in wanted:
        continue
    keys = [k for loop in loops for k, _ in loop]
    samples = {k: cad_cells._edge_samples(edges.FindKey(k), 4) for k in keys}
    normal = np.array(surf.Axis().Direction().Coord()) * (-1 if reverse else 1)
    pos, tri, nrm = cad_cells._plane_mesh(surf, reverse, loops, samples)
    metrics = {'surface_rounding_bound': 0.0}
    cad_axes = None
    if len(loops) > 1:
        up = np.array(surf.Axis().Direction().Coord())
        xdir = np.array(surf.XAxis().Direction().Coord())
        ydir = np.cross(up, xdir)
        cad_axes = np.array([xdir, ydir])
    result = polygon_merge.merge(
        pos, nrm, tri, np.tile(normal, (len(tri), 1)), metrics, cad_axes=cad_axes)
    sizes = np.diff(result.polygons.offsets)
    print('face %-4d loops=%-3d tris=%-5d -> pieces=%-5d max_sides=%-4d ngon>4:%-4d quads:%-4d tris:%d' % (
        index, len(loops), len(tri), len(sizes), int(sizes.max()),
        int(np.sum(sizes > 4)), int(np.sum(sizes == 4)), int(np.sum(sizes == 3))), flush=True)
