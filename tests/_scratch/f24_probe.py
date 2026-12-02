"""Where face 24's 106 mm actually comes from: edge chords or triangle interiors?

    python tests/_scratch/f24_probe.py [def] [face]

Dumps the worst triangles (3D edges + probes), the boundary chord lengths, and
the uv->3D metric, so we can tell whether adding interior points could help.
"""
import sys
sys.path.insert(0, "tests"); sys.path.insert(0, "app"); sys.path.insert(0, "tests/_scratch")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.gp import gp_Pnt
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.TopoDS import TopoDS

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FI = int(sys.argv[2]) if len(sys.argv) > 2 else 24
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})
samples = {k: C._edge_samples(edges.FindKey(k), n, None) for k, n in counts.items()}

surf, bounds, rev, loops, sides = faces[FI - 1]


def gap(pts):
    out = np.empty(len(pts))
    for i, p in enumerate(pts):
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*p), surf.Surface().Surface())
        out[i] = pr.LowerDistance() if pr.NbPoints() else 1e9
    return out


p, t, n = C._trim_mesh(surf, bounds, rev, loops, samples)
p = np.asarray(p, float)
A = p[t]
edge3 = np.linalg.norm(np.roll(A, -1, axis=1) - A, axis=2)
probes = np.concatenate([A.mean(1, keepdims=True), (A + np.roll(A, -1, axis=1)) * 0.5], axis=1)
d = gap(probes.reshape(-1, 3)).reshape(len(t), -1)
per = d.max(1)
area = 0.5 * np.linalg.norm(np.cross(A[:, 1] - A[:, 0], A[:, 2] - A[:, 0]), axis=1)
print("face %d: %d tris, area %.3f m2, total %.3f m2"
      % (FI, len(t), area.sum() / 1e6, area.sum() / 1e6))
print("chord lengths mm: p50 %.0f p90 %.0f max %.0f"
      % tuple(np.percentile(edge3.reshape(-1), [50, 90, 100])))
print("deviation mm: p50 %.2f p90 %.2f p99 %.2f max %.2f"
      % tuple(np.percentile(per, [50, 90, 99, 100])))

print("\nworst 8 triangles: dev(centroid, m01, m12, m20) / edges")
for i in np.argsort(-per)[:8]:
    print("  dev %7.2f  probes %s  edges %s  area %.4f"
          % (per[i], np.round(d[i], 1).tolist(), np.round(edge3[i], 0).tolist(), area[i] / 1e6))

# Boundary chords: how far each sample-to-sample chord sits from the surface.
chains = []
for loop in loops:
    pieces = [samples[k][::-1] if r else samples[k] for k, r in loop]
    chains.append(np.vstack([q if not j else q[1:] for j, q in enumerate(pieces)]))
for ci, chain in enumerate(chains):
    seg = np.linalg.norm(np.roll(chain, -1, axis=0) - chain, axis=1)
    mids = (chain + np.roll(chain, -1, axis=0)) * 0.5
    dm = gap(mids)
    print("\nring %d: %d pts, chord p50 %.0f max %.0f mm; chord-mid deviation p50 %.2f max %.2f mm"
          % (ci, len(chain), np.percentile(seg, 50), seg.max(),
             np.percentile(dm, 50), dm.max()))
    worst = np.argsort(-dm)[:5]
    for w in worst:
        print("   chord %6.0f mm  dev %6.2f mm  at %s" % (seg[w], dm[w], np.round(chain[w], 1).tolist()))
