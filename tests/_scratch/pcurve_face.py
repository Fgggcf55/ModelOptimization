"""Face 24 meshed as a real face whose wire is built from pcurves.

    python tests/_scratch/pcurve_face.py [def] [face] [deflection ...]

A 3D wire of chords leaves the surface, so MakeFace refuses it and BRepMesh has
nothing to mesh.  A wire whose edges are straight segments in (u, v) lifted onto
the surface is on the surface by construction -- the face is valid, BRepMesh adds
interior nodes to meet the deflection, and every boundary sample survives.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire, BRepBuilderAPI_MakeEdge
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.BRepCheck import BRepCheck_Analyzer
from OCP.Geom2d import Geom2d_Line
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopLoc import TopLoc_Location
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Dir2d, gp_Pnt, gp_Pnt2d

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
STEPS = [float(x) for x in sys.argv[3:]] or [2.0, 1.0, 0.5]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}
surf, bounds, rev, loops, sides = faces[FI - 1]
chains = []
for loop in loops:
    pieces = [samples[k][::-1] if r else samples[k] for k, r in loop]
    chains.append(np.vstack([q if not j else q[1:] for j, q in enumerate(pieces)]))
rings = [np.asarray(r, float) for r in C._surface_uv(surf, bounds, chains)]
surface = surf.Surface().Surface()

face = None
for ringset in rings:
    # a repeated sample is a zero-length edge, which no wire accepts
    step = np.linalg.norm(np.roll(ringset, -1, axis=0) - ringset, axis=1)
    ringset = ringset[step > 1e-9]
    print("ring %d pts after dedupe" % len(ringset))
    wire = BRepBuilderAPI_MakeWire()
    for (u0, v0), (u1, v1) in zip(ringset, np.roll(ringset, -1, axis=0)):
        du, dv = u1 - u0, v1 - v0
        span = float(np.hypot(du, dv))
        if span <= 1e-12:
            continue
        line = Geom2d_Line(gp_Pnt2d(u0, v0), gp_Dir2d(du / span, dv / span))
        made = BRepBuilderAPI_MakeEdge(line, surface, 0.0, span)
        if not made.IsDone():
            print("  edge failed at (%g,%g)->(%g,%g)" % (u0, v0, u1, v1))
            continue
        wire.Add(made.Edge())
    print("wire done %s" % wire.IsDone())
    maker = BRepBuilderAPI_MakeFace(surface, wire.Wire(), True)
    print("face done %s" % maker.IsDone())
    if maker.IsDone():
        face = maker.Face()
        print("valid %s" % BRepCheck_Analyzer(face).IsValid())

if face is not None:
    for step in STEPS:
        BRepMesh_IncrementalMesh(face, step, False, 0.5, False)
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(face, loc)
        if tri is None or not tri.NbTriangles():
            print("  step %.2f -> none" % step)
            continue
        uv = np.array([tri.UVNode(i).Coord() for i in range(1, tri.NbNodes() + 1)])
        outside = int((~C._inside_rings(uv, rings)).sum())
        print("  step %.2f: nodes %d tris %d, nodes outside domain %d" % (step, tri.NbNodes(), tri.NbTriangles(), outside))
        pos, _ = C._surface_points(surf, uv[:, 0], uv[:, 1], rev)
        T = np.array([tri.Triangle(i).Get() for i in range(1, tri.NbTriangles() + 1)]) - 1
        A = pos[T]
        probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)
        d = np.empty(len(probes.ravel()) // 3)
        for i, p in enumerate(probes.reshape(-1, 3)):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surface)
            d[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        per = d.reshape(len(T), -1).max(1)
        area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
        exact = np.vstack(chains)
        near = np.array([np.min(np.linalg.norm(pos - p, axis=1)) for p in exact])
        print("  step %.2f: dev p50 %.2f p90 %.2f p99 %.2f max %.2f  area %.3f m2  bpts kept %d/%d"
              % (step, *np.percentile(per, [50, 90, 99, 100]), area.sum() / 1e6,
                 int((near < 1e-3).sum()), len(exact)))
