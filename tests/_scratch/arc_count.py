"""How many points does MoI put on one circular trim edge, versus us?

The reference OBJ lives in the assembly's display frame while the STEP geometry is
in part-local coordinates, so the part is first rotated onto the reference (the
transform is axis-aligned and found by scoring the 24 signed permutations) and the
bounding boxes are then aligned.  Every circular edge of the source solid is
matched against the reference vertices that sit on it: that count is what MoI
used, and comparing it with ``_curve_count`` at the same policy says whether the
rule really is ``ceil(length / tolerance)`` equal arc length, and what the
tolerance was.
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

policy = (float(sys.argv[3]) if len(sys.argv) > 3 else 12.0, 0.0, 35.0)


def rotations():
    for perm in itertools.permutations(range(3)):
        for signs in itertools.product((1.0, -1.0), repeat=3):
            matrix = np.zeros((3, 3))
            for row, (axis, sign) in enumerate(zip(perm, signs)):
                matrix[row, axis] = sign
            if abs(np.linalg.det(matrix) - 1.0) < 1e-9:
                yield matrix


def cloud_of(path):
    points = []
    with open(path, "r", encoding="utf-8", errors="ignore") as handle:
        for line in handle:
            if line.startswith("v "):
                points.append([float(v) for v in line.split()[1:4]])
    return np.asarray(points)


def nearest(sample, cloud, block=64):
    out = np.empty(len(sample))
    for start in range(0, len(sample), block):
        chunk = sample[start : start + block]
        gap = np.linalg.norm(chunk[:, None, :] - cloud[None, :, :], axis=2)
        out[start : start + block] = gap.min(axis=1)
    return out


cloud = cloud_of(sys.argv[2])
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
    gap = nearest(turned[::7] + shift, cloud)
    score = float(np.median(gap))
    if best is None or score < best[0]:
        best = (score, matrix, shift)
score, matrix, shift = best
print(
    "frame: median point gap %.3f mm, rotation %s shift %s"
    % (score, np.array2string(matrix.astype(int)).replace("\n", " "), np.round(shift, 2).tolist())
)

rows = []
for index, edge in enumerate(edges, 1):
    curve = BRepAdaptor_Curve(edge)
    if int(curve.GetType()) != 1:
        continue
    circle = curve.Circle()
    centre = matrix @ np.asarray(circle.Location().Coord(), dtype=float) + shift
    axis = matrix @ np.asarray(circle.Axis().Direction().Coord(), dtype=float)
    xdir = matrix @ np.asarray(circle.XAxis().Direction().Coord(), dtype=float)
    ydir = np.cross(axis, xdir)
    radius = float(circle.Radius())
    a, b = curve.FirstParameter(), curve.LastParameter()
    length = GCPnts_AbscissaPoint.Length_s(curve, a, b)
    rel = cloud - centre
    height = rel @ axis
    radial = rel - np.outer(height, axis)
    gap = np.abs(np.linalg.norm(radial, axis=1) - radius)
    angle = np.degrees(np.arctan2(radial @ ydir, radial @ xdir))
    on = (gap < 0.01) & (np.abs(height) < 0.01)
    if abs(b - a) >= 2 * np.pi - 1e-6:
        keep = on
    else:
        low, high = sorted((np.degrees(a), np.degrees(b)))
        keep = np.zeros(len(cloud), dtype=bool)
        for turn in (-360.0, 0.0, 360.0):
            keep |= on & (angle + turn >= low - 1e-6) & (angle + turn <= high + 1e-6)
    count = int(keep.sum())
    ours = C._curve_count(curve, a, b, *policy, 4000) if length > 1e-9 else 0
    rows.append((index, radius, length, np.rad2deg(abs(b - a)), ours, count))

rows.sort(key=lambda r: -r[2])
print("%-6s %-8s %-9s %-7s %-6s %-6s %-8s %-8s"
      % ("edge", "radius", "length", "sweep", "ours", "ref", "len/ref", "len/ours"))
for index, radius, length, sweep, ours, count in rows[:35]:
    print("%-6d %-8.3f %-9.3f %-7.3f %-6d %-6d %-8.3f %-8.3f"
          % (index, radius, length, sweep, ours, count,
             length / count if count else float("nan"),
             length / ours if ours else float("nan")))
paired = [(o, c, l) for _, _, l, _, o, c in rows if c and o]
if paired:
    same = sum(1 for o, c, _ in paired if o == c)
    print("edges paired %d, identical counts %d" % (len(paired), same))
    print("ours/ref", np.round(np.percentile([o / c for o, c, _ in paired], [5, 50, 95]), 3).tolist())
    print("length/ref point",
          np.round(np.percentile([l / c for _, c, l in paired], [5, 50, 95]), 3).tolist())
    print("exact ceil(len/tol) matches:",
          {tol: int(sum(min(4000, np.ceil(l / tol)) == c for _, c, l in paired))
           for tol in (0.5, 0.8, 1.0, 1.5, 2.0, 3.0)})
