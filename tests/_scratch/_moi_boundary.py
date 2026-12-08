"""How many points does MoI put on each face's boundary?

Everything in rounds 142-146 was inference from our own numbers.  The reference OBJ
has the answer: project each face's polygons into its own (u, v) box and count the
vertices sitting on each side.  Compare that with the counts `_grid_counts` gives the
same sides, and the boundary rule stops being a guess.

    python tests/_scratch/_moi_boundary.py [def] [face,...]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")

import numpy as np
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve, GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

from forgebridge import cad_cells as C, cad_source

DEF = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACES = [int(x) for x in (sys.argv[2] if len(sys.argv) > 2 else "1,4,21,24,26,29").split(",")]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
OBJ = Path("D:/moi_capture/_oracle/hull4_moi.obj")
OWNER = Path("tests/_scratch/_out/moi_owner.json")
MOI_AXES = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]])


def load_moi():
    verts, polys = [], []
    for line in OBJ.open(encoding="utf-8", errors="ignore"):
        if line.startswith("v "):
            verts.append([float(x) for x in line.split()[1:4]])
        elif line.startswith("f "):
            polys.append([int(token.split("/")[0]) - 1 for token in line.split()[1:]])
    owner = np.asarray(json.loads(OWNER.read_text())["owner"])
    return np.asarray(verts, float) @ MOI_AXES.T, polys, owner


vertices, polys, owner = load_moi()
_, label = cad_source.read_definition(STORE / ("%d.xbf" % DEF))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
classes = {}
faces, edges = C._faces(shape, tolerant=True, classes=classes)
extras = {}
counts, _estimate = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

# A tolerance in the parameter is not a tolerance in millimetres: face 21's fitted
# sides sit up to 21 um off their own bound, which is hundreds of parameter units here.
# Scale the 0.05 mm reading by each direction's own millimetres-per-parameter.
EPS_MM = 0.05
for face in FACES:
    index = face - 1
    surf, bounds, reverse, loops, sides = faces[index]
    (u0, u1), (v0, v1) = np.reshape(bounds, (2, 2))
    spans = {}
    for axis in (0, 1):
        curve, a, b = C._iso(surf, bounds, axis, 0.5)
        points = np.asarray([curve.Value(float(t)).Coord() for t in np.linspace(a, b, 17)])
        length = float(np.linalg.norm(np.diff(points, axis=0), axis=1).sum())
        spans[axis] = length / max(abs(b - a), 1e-12)
    eps_u = EPS_MM / max(spans[0], 1e-9)
    eps_v = EPS_MM / max(spans[1], 1e-9)
    used = np.unique(np.concatenate([p for k, p in enumerate(polys) if owner[k] == index]))
    # A MoI vertex lies on the face's *boundary curves*, not on the uv box: on a
    # trimmed face those curves are interior to the box.  Measure the distance to each
    # edge's own sampled polyline instead, and count per side class.
    def segments(points):
        a = points[:-1]
        b = points[1:]
        d = b - a
        length2 = np.maximum((d * d).sum(1), 1e-24)
        return a, d, length2

    side_points = {}
    for key, side in (classes.get(index) or {}).items():
        points = samples.get(key)
        if points is None or len(points) < 2:
            continue
        key_points = side_points.setdefault(side, [])
        key_points.append(np.asarray(points, float))

    curves = []
    for key in [k for loop in loops for k, _ in loop]:
        adaptor = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
        first, last = adaptor.FirstParameter(), adaptor.LastParameter()
        dense = np.asarray([adaptor.Value(float(t)).Coord()
                            for t in np.linspace(first, last, 400)])
        curves.append((classes.get(index, {}).get(key), dense))

    def boundary_distance(point):
        best, where = 1e9, None
        for side, dense in curves:
            a = dense[:-1]
            d = np.diff(dense, axis=0)
            length2 = np.maximum((d * d).sum(1), 1e-24)
            t = np.clip(((point - a) * d).sum(1) / length2, 0.0, 1.0)
            distance = float(np.linalg.norm(a + d * t[:, None] - point, axis=1).min())
            if distance < best:
                best, where = distance, side
        return best, where

    sides_seen = {0: 0, 1: 0, 2: 0, 3: 0, None: 0}
    for point in vertices[used]:
        distance, side = boundary_distance(np.asarray(point, float))
        if distance <= EPS_MM:
            sides_seen[side] = sides_seen.get(side, 0) + 1
    ours = {0: 0, 1: 0, 2: 0, 3: 0}
    for key, side in (classes.get(index) or {}).items():
        if side is not None:
            ours[side] += counts.get(key, 0)
    print("face %2d  MoI on sides u0 %3d u1 %3d v0 %3d v1 %3d trim %3d   ours u0 %3d u1 %3d v0 %3d v1 %3d"
          % (face, sides_seen[0], sides_seen[1], sides_seen[2], sides_seen[3],
             sides_seen[None], ours[0], ours[1], ours[2], ours[3]))
