"""Per-segment sag of a grid face's own boundary chains, edge by edge.

    python tests/_scratch/side_sag.py [def] [face ...]

If a cell's worst probe sits on a segment of the boundary chain rather than on an
interior diagonal, no interior node can fix it: the segment is a chord of a CAD
edge and only a finer sample count on that edge can.  This separates the two by
measuring each boundary segment's midpoint against the face's surface, and prints
each edge's own length, total turn and bow.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
sys.path.insert(0, "tests/_scratch")

import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.TopoDS import TopoDS
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt

STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]

doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

for fi in WANT:
    surf, bounds, rev, loops, sides = faces[fi - 1]
    surface = surf.Surface().Surface()
    order = sorted(sides)
    print("\nface %d  cells %s" % (fi, {k: sides[k]["cells"] for k in order}))
    for si in order:
        entry = sides[si]
        if entry["pole"]:
            print("  side %d: pole" % si)
            continue
        chain = C._side_points(entry, samples)
        seg = np.linalg.norm(np.diff(chain, axis=0), axis=1)
        mids = (chain[:-1] + chain[1:]) * 0.5
        dev = np.empty(len(mids))
        for i, p in enumerate(mids):
            pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*map(float, p)), surface)
            dev[i] = pr.LowerDistance() if pr.NbPoints() else np.inf
        print("  side %d: %d pts, %d segs, chord p50 %.0f max %.0f mm, mid dev p50 %.2f max %.2f mm"
              % (si, len(chain), len(seg), np.median(seg), seg.max(),
                 np.median(dev), dev.max()))
        for o in np.argsort(-dev)[:3]:
            print("     chord %5.0f mm  dev %6.2f mm" % (seg[o], dev[o]))

    seen = set()
    print("  edges on this face:")
    for si in order:
        entry = sides[si]
        for key, inv in entry["segs"]:
            if key in seen:
                continue
            seen.add(key)
            curve = BRepAdaptor_Curve(TopoDS.Edge_s(edges.FindKey(key)))
            length = GCPnts_AbscissaPoint.Length_s(curve)
            a, b = curve.FirstParameter(), curve.LastParameter()
            pts = np.array([curve.Value(a + (b - a) * t).Coord() for t in np.linspace(0, 1, 121)])
            turn = np.degrees(np.arccos(np.clip(np.dot(
                (pts[1] - pts[0]) / np.linalg.norm(pts[1] - pts[0]),
                (pts[-1] - pts[-2]) / np.linalg.norm(pts[-1] - pts[-2])), -1, 1)))
            d = pts[-1] - pts[0]
            t = np.clip(((pts - pts[0]) @ d) / max(d @ d, 1e-12), 0, 1)
            bow = np.linalg.norm(pts - (pts[0] + t[:, None] * d), axis=1).max()
            print("     edge %4d  cells %2d  length %7.0f mm  turn %4.1f deg  bow %5.1f mm"
                  % (key, counts[key] - 1, length, turn, bow))
