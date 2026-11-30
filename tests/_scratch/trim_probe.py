"""Try to triangulate the faces ``_faces`` refuses, without touching the part.

The fallback has to keep the boundary samples the neighbouring walls use, so the
only candidates are triangulations driven by those samples: ear clipping in the
surface's own UV, or a face built from the sample wires and given to BRepMesh.

    trim_probe.py <part.stp> [angle]
"""

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "app"))

from forgebridge.cad_cells import (  # noqa: E402
    _children, _curve_count, _edge_samples, _faces, _wire_edges,
)
from forgebridge.cad_source import read_step  # noqa: E402

from OCP.BRep import BRep_Builder  # noqa: E402
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface  # noqa: E402
from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon  # noqa: E402
from OCP.BRepCheck import BRepCheck_Analyzer  # noqa: E402
from OCP.BRepMesh import BRepMesh_IncrementalMesh  # noqa: E402
from OCP.BRepTools import BRepTools  # noqa: E402
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf  # noqa: E402
from OCP.gp import gp_Pnt  # noqa: E402
from OCP.TDF import TDF_LabelSequence  # noqa: E402
from OCP.TopAbs import TopAbs_FACE, TopAbs_FORWARD, TopAbs_REVERSED, TopAbs_WIRE  # noqa: E402
from OCP.TopLoc import TopLoc_Location  # noqa: E402
from OCP.TopoDS import TopoDS, TopoDS_Compound  # noqa: E402
from OCP.TopTools import TopTools_IndexedMapOfShape  # noqa: E402
from OCP.XCAFDoc import XCAFDoc_DocumentTool  # noqa: E402


def single(face):
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, face)
    return compound


def loops_of(face):
    edges = TopTools_IndexedMapOfShape()
    face = TopoDS.Face_s(face.Oriented(TopAbs_FORWARD))
    wires = list(_children(face, TopAbs_WIRE, TopoDS.Wire_s))
    outline = BRepTools.OuterWire_s(face)
    wires.sort(key=lambda w: not w.IsSame(outline))
    loops = []
    for wire in wires:
        loop = []
        for edge in _wire_edges(wire, face):
            loop.append((edges.Add(edge), edge.Orientation() == TopAbs_REVERSED))
        loops.append(loop)
    return face, edges, loops


def counts_of(edges, angle):
    counts = {}
    for key in range(1, edges.Size() + 1):
        edge = TopoDS.Edge_s(edges.FindKey(key))
        curve = BRepAdaptor_Curve(edge)
        if BRep_Tool_Degenerated(edge):
            counts[key] = 1
            continue
        counts[key] = _curve_count(
            curve, curve.FirstParameter(), curve.LastParameter(), angle, 0.0, 35.0, 100000
        )
    return counts


def BRep_Tool_Degenerated(edge):
    from OCP.BRep import BRep_Tool
    return BRep_Tool.Degenerated_s(edge)


def boundary(loops, samples):
    rings = []
    for loop in loops:
        pieces = [samples[k][::-1] if rev else samples[k] for k, rev in loop]
        rings.append(np.vstack([p if not i else p[1:] for i, p in enumerate(pieces)]))
    return rings


def route_face(surf, rings):
    maker = None
    for ring in rings:
        wire = BRepBuilderAPI_MakePolygon()
        for v in ring:
            wire.Add(gp_Pnt(*v))
        wire.Close()
        if not wire.IsDone():
            return "polygon failed", 0
        if maker is None:
            maker = BRepBuilderAPI_MakeFace(surf.Surface().Surface(), wire.Wire(), True)
        else:
            maker.Add(wire.Wire())
    if not maker.IsDone():
        return "makeface failed", 0
    face = maker.Face()
    ok = BRepCheck_Analyzer(face).IsValid()
    loc = TopLoc_Location()
    for deflection in (1e4, 1e3, 100.0, 10.0, 1.0):
        BRepMesh_IncrementalMesh(face, deflection, False, 1.0, False)
        mesh = BRep_Tool_Tri(face, loc)
        if mesh is not None and mesh.NbTriangles():
            return "valid=%s tris=%d at %g" % (ok, mesh.NbTriangles(), deflection), mesh.NbTriangles()
    return "valid=%s no triangles" % ok, 0


def BRep_Tool_Tri(face, loc):
    from OCP.BRep import BRep_Tool
    return BRep_Tool.Triangulation_s(face, loc)


def uv_rings(surf, bounds, rings):
    srf = surf.Surface().Surface()
    u0, u1, v0, v1 = bounds
    out = []
    for ring in rings:
        uv = []
        for point in ring:
            probe = GeomAPI_ProjectPointOnSurf(gp_Pnt(*point), srf, u0, u1, v0, v1)
            if not probe.NbPoints():
                return None
            u, v = probe.LowerDistanceParameters()
            uv.append((u, v))
        out.append(np.asarray(uv))
    return out


def main():
    path = sys.argv[1]
    angle = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
    doc, _ = read_step(path, lambda *a, **k: None)
    tool = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    roots = TDF_LabelSequence()
    tool.GetFreeShapes(roots)
    total = bad = 0
    for i in range(1, roots.Length() + 1):
        shape = tool.GetShape_s(roots.Value(i))
        for raw in _children(shape, TopAbs_FACE, TopoDS.Face_s):
            total += 1
            try:
                _faces(single(raw))
                continue
            except Exception as exc:  # noqa: BLE001
                bad += 1
                reason = str(exc)
            face, edges, loops = loops_of(raw)
            surf = BRepAdaptor_Surface(face)
            bounds = np.asarray(BRepTools.UVBounds_s(face)).reshape(2, 2).ravel()
            counts = counts_of(edges, angle)
            samples = {k: _edge_samples(edges.FindKey(k), n) for k, n in counts.items()}
            rings = boundary(loops, samples)
            uv = uv_rings(surf, bounds, rings)
            said, tris = route_face(surf, rings)
            print("face %3d  %-9s  %s" % (total, ["plane", "cyl", "cone"][int(surf.GetType())] if int(surf.GetType()) < 3 else "?", reason))
            print("   rings %d  verts %s  uv %s"
                  % (len(rings), [len(r) for r in rings],
                     "projected" if uv is not None else "failed"))
            if uv is not None:
                flat = np.vstack(uv)
                rel = uv[0] - uv[0].mean(0)
                area = 0.5 * abs(float(np.cross(rel, np.roll(rel, -1, axis=0)).sum()))
                print("   uv span %s  outer uv area %.3f"
                      % (np.round(np.ptp(flat, axis=0), 3).tolist(), area))
            print("   makeface: %s" % said)
    print("%s: %d faces, %d refused" % (os.path.basename(path), total, bad))


main()
