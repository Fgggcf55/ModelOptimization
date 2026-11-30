"""What does the reference mesh do with one small cylindrical feature?

The four faces that used to drop part 04 off the CAD path are small tubes and
collars.  This finds every circular edge of the source solid, brings the
reference mesh into the same frame (axis-aligned rotation, solved by scoring the
24 signed permutations), and reports how many reference polygons and vertices lie
on the very cylinder or cone that edge belongs to.  That is the target the trim
mesh has to hit: a handful of quads instead of a triangle fan.
"""
import itertools
import sys

sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.TopAbs import TopAbs_EDGE
from OCP.TopoDS import TopoDS


def rotations():
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1.0, -1.0), repeat=3):
            matrix = np.zeros((3, 3))
            for row, (axis, sign) in enumerate(zip(perm, signs)):
                matrix[row, axis] = sign
            if abs(np.linalg.det(matrix) - 1.0) < 1e-9:
                yield matrix


def read_obj(path):
    verts, faces = [], []
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("v "):
                verts.append([float(v) for v in line.split()[1:4]])
            elif line.startswith("f "):
                faces.append([int(tok.split("/")[0]) - 1 for tok in line.split()[1:]])
    return np.asarray(verts), faces


def nearest(sample, cloud, block=64):
    out = np.empty(len(sample))
    for start in range(0, len(sample), block):
        chunk = sample[start : start + block]
        gap = np.linalg.norm(chunk[:, None, :] - cloud[None, :, :], axis=2)
        out[start : start + block] = gap.min(axis=1)
    return out


cloud, faces = read_obj(sys.argv[2])
reader = STEPControl_Reader()
if reader.ReadFile(sys.argv[1]) != IFSelect_RetDone:
    raise SystemExit("cannot read %s" % sys.argv[1])
reader.TransferRoots()
shape = reader.OneShape()
edges = list(C._children(shape, TopAbs_EDGE, TopoDS.Edge_s))

probe = []
for edge in edges:
    curve = BRepAdaptor_Curve(edge)
    a, b = curve.FirstParameter(), curve.LastParameter()
    for t in np.linspace(a, b, 5):
        probe.append(curve.Value(float(t)).Coord())
probe = np.asarray(probe)

best = None
for matrix in rotations():
    turned = probe @ matrix.T
    shift = cloud.min(0) - turned.min(0)
    score = float(np.median(nearest(turned[::7] + shift, cloud)))
    if best is None or score < best[0]:
        best = (score, matrix, shift)
score, matrix, shift = best
print("frame gap %.3f mm" % score)

rows = []
for index, edge in enumerate(edges, 1):
    curve = BRepAdaptor_Curve(edge)
    if int(curve.GetType()) != 1:
        continue
    circle = curve.Circle()
    centre = matrix @ np.asarray(circle.Location().Coord(), dtype=float) + shift
    axis = matrix @ np.asarray(circle.Axis().Direction().Coord(), dtype=float)
    radius = float(circle.Radius())
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    rel = cloud - centre
    height = rel @ axis
    gap = np.abs(np.linalg.norm(rel - np.outer(height, axis), axis=1) - radius)
    on = gap < 0.02
    if on.sum() < 3:
        continue
    lo, hi = float(height[on].min()), float(height[on].max())
    # Which reference polygons sit entirely on the same cylinder, within that band?
    inside = on & (height > lo - 0.02) & (height < hi + 0.02)
    whole = sum(1 for face in faces if all(inside[i] for i in face))
    rows.append((radius, length, np.rad2deg(abs(b - a)), hi - lo, int(on.sum()), whole, index))

groups = {}
for radius, length, sweep, tall, verts, whole, index in rows:
    key = round(radius, 3)
    if key not in groups or (tall, length) > (groups[key][3], groups[key][1]):
        groups[key] = (radius, length, sweep, tall, verts, whole, index)
print("%-8s %-9s %-7s %-7s %-7s %-8s %-6s" % ("radius", "length", "sweep", "height", "verts", "polygons", "edges"))
counts = {}
for radius, *_ in rows:
    counts[round(radius, 3)] = counts.get(round(radius, 3), 0) + 1
for key in sorted(groups):
    radius, length, sweep, tall, verts, whole, index = groups[key]
    print("%-8.3f %-9.3f %-7.2f %-7.2f %-7d %-8d %-6d"
          % (radius, length, sweep, tall, verts, whole, counts[key]))
