"""Scratch: dump the trim structure of faces the iso-cell tessellator rejects."""
import sys, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

import numpy as np
from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_WIRE, TopAbs_REVERSED, TopAbs_FORWARD
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Surface, BRepAdaptor_Curve2d
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.BRep import BRep_Tool
from OCP.GeomAbs import GeomAbs_Line

from forgebridge.cad_cells import _faces, _children, _wire_edges, UnsupportedSurface, CAD_CANDIDATE_ERRORS

src = sys.argv[1]
want = sys.argv[2] if len(sys.argv) > 2 else None
show = int(sys.argv[3]) if len(sys.argv) > 3 else 3

reader = STEPControl_Reader()
reader.ReadFile(src)
reader.TransferRoots()
shape = reader.OneShape()

face_list = []
it = TopExp_Explorer(shape, TopAbs_FACE)
while it.More():
    face_list.append(TopoDS.Face_s(it.Current()))
    it.Next()

shown = 0
stats = collections.Counter()
for index, f in enumerate(face_list):
    try:
        _faces(f)
        continue
    except UnsupportedSurface as exc:
        kind = str(exc)
    except CAD_CANDIDATE_ERRORS as exc:
        kind = 'error: ' + str(exc)[:40]
    stats[kind] += 1
    if want and want not in kind:
        continue
    if shown >= show:
        continue
    shown += 1
    face = TopoDS.Face_s(f.Oriented(TopAbs_FORWARD))
    surf = BRepAdaptor_Surface(f)
    bounds = BRepTools.UVBounds_s(face)
    print('=' * 70)
    print('face %d  %s  reverse=%s  bounds=%s' % (
        index, surf.GetType(), f.Orientation() == TopAbs_REVERSED,
        np.round(bounds, 4).tolist()))
    wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
    print('wires', len(wires))
    for w in wires:
        for e in _wire_edges(w, face):
            c2 = BRepAdaptor_Curve2d(e, face)
            first, last = c2.FirstParameter(), c2.LastParameter()
            ends = np.array([c2.Value(t).Coord() for t in (first, last)])
            print('  edge deg=%-5s %-18s ends=%s' % (
                BRep_Tool.Degenerated_s(e), c2.GetType(),
                np.round(ends, 4).tolist()))
print('--- rejected:', dict(stats))
