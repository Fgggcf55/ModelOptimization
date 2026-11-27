"""Scratch: per-face support of the CAD iso-cell tessellator on a real STEP."""
import sys, collections
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'app'))

from OCP.STEPControl import STEPControl_Reader
from OCP.IFSelect import IFSelect_RetDone
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_FACE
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

counts = collections.Counter()
kinds = collections.Counter()
per_part_bad = 0
parts = 0
it = TopExp_Explorer(shape, TopAbs_FACE)
while it.More():
    f = TopoDS.Face_s(it.Current())
    it.Next()
    kind = BRepAdaptor_Surface(f).GetType()
    kinds[str(kind)] += 1
    try:
        _faces(f)
        counts['<ok>'] += 1
    except UnsupportedSurface as exc:
        counts[str(exc)] += 1
    except CAD_CANDIDATE_ERRORS as exc:
        counts[type(exc).__name__ + ': ' + str(exc)[:40]] += 1

total = sum(counts.values())
print(f'faces={total}')
print('--- surface type ---')
for k, v in kinds.most_common():
    print(f'{v:6d}  {k}')
print('--- support ---')
for k, v in counts.most_common():
    print(f'{v:6d}  {100*v/total:5.1f}%  {k}')
