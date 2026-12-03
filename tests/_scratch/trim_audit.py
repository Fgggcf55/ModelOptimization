"""Why one trim face carries the triangles it does, and where its worst facets sit.

    python tests/_scratch/trim_audit.py [def] [face ...]

Prints, for each named face: the surface type and parameter rectangle, every
loop edge with its length, its count, the sag that count leaves and who else
owns it, then tessellates that face alone and lists the worst triangles with a
note saying whether they touch the shared boundary.  The deviation ruler is the
export's own -- triangle centroid and three edge midpoints, projected onto the
face (``deviation.py``).
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [24, 25]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

owners = {}
for ti, (_, _, _, loops, _) in enumerate(faces):
    for loop in loops:
        for key, _ in loop:
            owners.setdefault(key, set()).add(ti + 1)


def gap(surf, pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        if isinstance(surf, BRepAdaptor_Surface):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
            out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
        else:
            out[i] = abs(surf.Distance(gp_Pnt(*p)))
    return out


def probes(A):
    return np.concatenate([A.mean(1, keepdims=True),
                           (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)


for fid in WANT:
    surf, bounds, rev, loops, sides = faces[fid - 1]
    print("=== face %d  %s  bounds %s  rev %s  %s"
          % (fid, surf.DynamicType().Name(), np.round(bounds, 4).tolist(), rev,
             "trim" if sides is None else ("grid" if sides else "plane")))
    for loop in loops:
        for key, inv in loop:
            edge = TopoDS.Edge_s(edges.FindKey(key))
            curve = BRepAdaptor_Curve(edge)
            length = GCPnts_AbscissaPoint.Length_s(
                curve, curve.FirstParameter(), curve.LastParameter())
            n = int(counts.get(key, 1))
            sag = 0.0 if BRep_Tool.Degenerated_s(edge) else C._edge_sag(edge, n)
            print("  edge %3d inv %d  len %8.2f  count %3d  chord %7.2f  sag %7.2f"
                  "  owners %s%s"
                  % (key, int(inv), length, n, length / n, sag,
                     sorted(owners.get(key, ())),
                     "  GRID" if any(
                         sides and k == key
                         for entry in (sides or {}).values()
                         for k, _ in entry["segs"]) else ""))
    p, t, nrm = C._trim_mesh(surf, bounds, rev, loops, samples)
    p = np.asarray(p, float)
    t = np.asarray(t)
    A = p[t]
    area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
    d = gap(surf, probes(A).reshape(-1, 3)).reshape(len(t), -1)
    per = d.max(1)
    # Boundary vertices are the shared samples themselves, bit for bit.
    shared = np.vstack([samples[k][::-1] if inv else samples[k]
                        for loop in loops for k, inv in loop])
    tag = np.zeros(len(p), bool)
    for i, point in enumerate(p):
        if np.min(np.linalg.norm(shared - point, axis=1)) < 1e-9:
            tag[i] = True
    order = np.argsort(per)[::-1][:12]
    print("  tris %d  area %.3f m2  boundary vertices %d / %d  p50 %.3f p90 %.3f max %.3f"
          % (len(t), area.sum() / 1e6, tag.sum(), len(p),
             *np.percentile(per, [50, 90, 100])))
    print("  worst:  idx    dev    area cm2  edge len mm  on boundary")
    for i in order:
        tri = t[i]
        el = np.linalg.norm(A[i] - np.roll(A[i], -1, axis=1), axis=1)
        print("        %4d %7.3f %9.1f  %s  %s"
              % (i, per[i], area[i] * 1e4, np.round(el, 1).tolist(),
                 "".join("B" if tag[v] else "-" for v in tri)))
    print()
