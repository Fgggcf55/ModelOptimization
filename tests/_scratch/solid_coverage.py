"""Scratch: per-solid support of the CAD iso-cell tessellator on a real STEP."""
import sys, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE, TopAbs_SOLID, TopAbs_SHELL, TopAbs_COMPOUND
from OCP.TopoDS import TopoDS
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import GeomAbs_Plane

from forgebridge.cad_cells import _faces, UnsupportedSurface, CAD_CANDIDATE_ERRORS

src = sys.argv[1]
reader = STEPControl_Reader()
if reader.ReadFile(src) != IFSelect_RetDone:
    raise SystemExit('read failed')
reader.TransferRoots()
shape = reader.OneShape()

solids = []
it = TopExp_Explorer(shape, TopAbs_SOLID)
while it.More():
    solids.append(TopoDS.Solid_s(it.Current()))
    it.Next()
if not solids:
    solids = [shape]

outcome = collections.Counter()
allplanar = 0
faces_per_solid = []
for solid in solids:
    faces = []
    fe = TopExp_Explorer(solid, TopAbs_FACE)
    while fe.More():
        faces.append(TopoDS.Face_s(fe.Current()))
        fe.Next()
    faces_per_solid.append(len(faces))
    if faces and not any(BRepAdaptor_Surface(f).GetType() != GeomAbs_Plane for f in faces):
        allplanar += 1
    try:
        _faces(solid)
        outcome['<ok>'] += 1
    except UnsupportedSurface as exc:
        outcome[str(exc)] += 1
    except CAD_CANDIDATE_ERRORS as exc:
        outcome[type(exc).__name__ + ': ' + str(exc)[:40]] += 1

total = sum(outcome.values())
print(f'solids={total}  faces={sum(faces_per_solid)}  planar-only solids={allplanar}')
for k, v in outcome.most_common():
    print(f'{v:6d}  {100*v/total:5.1f}%  {k}')
