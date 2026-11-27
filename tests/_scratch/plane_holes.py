"""Scratch: dump planar faces that carry inner wires, with hole UV boxes."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

import numpy as np
from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_WIRE, TopAbs_FORWARD
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve2d
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.GeomAbs import GeomAbs_Plane

from forgebridge.cad_cells import _children, _wire_edges

src = sys.argv[1]
reader = STEPControl_Reader()
reader.ReadFile(src)
reader.TransferRoots()
shape = reader.OneShape()

faces = []
it = TopExp_Explorer(shape, TopAbs_FACE)
while it.More():
    faces.append(TopoDS.Face_s(it.Current()))
    it.Next()

rows = []
for index, f in enumerate(faces):
    surf = BRepAdaptor_Surface(f, True)
    if surf.GetType() != GeomAbs_Plane:
        continue
    face = TopoDS.Face_s(f.Oriented(TopAbs_FORWARD))
    wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
    if len(wires) < 2:
        continue
    boxes = []
    for w in wires:
        uv = []
        for e in _wire_edges(w, face):
            c2 = BRepAdaptor_Curve2d(e, face)
            for t in np.linspace(c2.FirstParameter(), c2.LastParameter(), 24):
                uv.append(c2.Value(float(t)).Coord())
        uv = np.asarray(uv)
        boxes.append((uv.min(axis=0), uv.max(axis=0), len(np.unique(uv, axis=0))))
    rows.append((index, len(wires), len(list(_wire_edges(wires[0], face))), boxes))

rows.sort(key=lambda r: -r[1])
print('planar faces with inner wires:', len(rows))
for index, nw, outer_edges, boxes in rows[:8]:
    print('=' * 70)
    print('face %d  wires=%d  outer_edges=%d' % (index, nw, outer_edges))
    lo = np.min([b[0] for b in boxes], axis=0)
    hi = np.max([b[1] for b in boxes], axis=0)
    print('  uv box lo=%s hi=%s span=%s' % (np.round(lo, 2), np.round(hi, 2), np.round(hi - lo, 2)))
    for k, (a, b, n) in enumerate(boxes[1:]):
        print('   hole %2d  u=%8.2f..%8.2f  v=%8.2f..%8.2f  pts=%d  size=%.1fx%.1f' % (
            k, a[0], b[0], a[1], b[1], n, b[0] - a[0], b[1] - a[1]))
