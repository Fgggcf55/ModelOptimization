"""Do our plate columns sit where MoI's do, or only as many?

    python tests/_scratch/plate_match.py [def] [face]

``node_share.py`` says face 23's vertices are a median 485 mm from MoI's, but
half of ours are on a middle row MoI does not have at all (it is 15x1, we are
15x2), so the number conflates rows with columns.  Section 159 argued the 15
columns were placed by sag grading; this probe asks whether that placement lands
on MoI's own column positions or merely reaches the same sag somewhere else.

Both sides are projected to the face's (u, v); the v extremes are kept (the
boundary rows both sides share), the u positions are compared along that row.
"""
import sys
from pathlib import Path

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 23
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
extras = {}
counts, est = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, extras)
samples = {k: C._edge_samples(edges.FindKey(k), n, extras.get(k)) for k, n in counts.items()}

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)

surf, bounds, rev, loops, sides = faces[FACE - 1]
p, t, n = C._grid_mesh(surf, bounds, rev, sides, samples)


def uvs(P):
    out = []
    for q in P:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in q]), surf.Surface().Surface())
        out.append(pr.LowerDistanceParameters() if pr.NbPoints() else (np.nan, np.nan))
    return np.array(out)


# MoI vertices on this face: those used by polygons that lie on it
surfs = [f[0] for f in faces]
owner = []
for f in F:
    P = V[f]
    best, where = 1e9, -1
    for k, s in enumerate(surfs):
        d = max(abs(s.Distance(gp_Pnt(*[float(x) for x in q])) if not hasattr(s, "Surface")
                    else GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in q]),
                                                    s.Surface().Surface()).LowerDistance())
                for q in P)
        if d < best:
            best, where = d, k
    owner.append(where)

moi = V[np.unique(np.concatenate([F[i] for i in range(len(F)) if owner[i] == FACE - 1]))]
mu, mv = uvs(moi)[:, 0], uvs(moi)[:, 1]
ou, ov = uvs(p)[:, 0], uvs(p)[:, 1]

for tag, lo, hi, U, Vv in (("mine", ou, ov, ou, ov), ("moi", mu, mv, mu, mv)):
    print("%s: u %d distinct, v %d distinct" % (tag, len(np.unique(np.round(U, 6))),
                                                len(np.unique(np.round(Vv, 6)))))

for name, mask in (("v=min", ov <= np.min(ov) + 1e-6), ("v=max", ov >= np.max(ov) - 1e-6)):
    a = np.sort(ou[mask])
    b = np.sort(mu[np.abs(mv - (np.min(mv) if "min" in name else np.max(mv))) < 1e-6])
    if not len(a) or not len(b):
        continue
    print()
    print("%s: ours %d columns, moi %d" % (name, len(a), len(b)))
    print("  ours  " + " ".join("%.4f" % x for x in a))
    print("  moi   " + " ".join("%.4f" % x for x in b))
    dist = np.abs(a[:, None] - b[None, :]).min(1)
    print("  each of ours -> nearest moi: max %.4f  mean %.4f  (1.0 = whole span)"
          % (dist.max(), dist.mean()))
