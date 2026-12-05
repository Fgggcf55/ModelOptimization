"""What accumulated turn does each of MoI's leaves actually carry?

    python tests/_scratch/leaf_angle.py [def] [face ...]

pave_probe.py runs the read rule with the angle gate and gets 1 leaf at 12
degrees (per-span) or 10 (whole-net sum) on face 23, where MoI has 15.  Either
the gate constant is not 12, or the reading is not the control net's.  This
probe sidesteps both: it takes MoI's own leaf boundaries from the oracle, then
integrates the *geometric* turn (tangent angle along the surface) over each
leaf.  If their maximum sits at 12, the constant is right and our net reading is
wrong; if it sits near half that, the constant is not 12.
"""
import json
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
WANT = [int(x) for x in sys.argv[2:]] or [23, 26]
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
owner = np.array(json.loads(Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])

V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    return pr.LowerDistanceParameters() if pr.NbPoints() else None


N = 6000
for n in WANT:
    surf = faces[n - 1][0]
    bb = surf.Surface().Surface().Bounds()
    u0, u1, v0, v1 = bb[0], bb[1], bb[2], bb[3]
    # geometric turn, integrated on the mid-isoline
    us = np.linspace(u0, u1, N + 1)
    vv = 0.5 * (v0 + v1)
    P = np.array([[surf.Value(float(u), float(vv)).X(), surf.Value(float(u), float(vv)).Y(),
                   surf.Value(float(u), float(vv)).Z()] for u in us])
    t = np.diff(P, axis=0)
    L = np.linalg.norm(t, axis=1)
    t = t / np.maximum(L, 1e-12)[:, None]
    ang = np.degrees(np.arccos(np.clip((t[:-1] * t[1:]).sum(1), -1.0, 1.0)))
    cum = np.concatenate([[0.0], np.cumsum(ang)])          # turn from u0, at index i
    cum_len = np.concatenate([[0.0], np.cumsum(L)])

    # MoI's leaves on this face, as u intervals
    idx = np.where(owner == n - 1)[0]
    segs = []
    for i in idx:
        uvs = [uv_of(surf, V[j]) for j in F[i]]
        uvs = [x for x in uvs if x is not None]
        if uvs:
            segs.append((min(x[0] for x in uvs), max(x[0] for x in uvs)))
    segs = sorted(set((round(a, 5), round(b, 5)) for a, b in segs if b - a > 1e-6))
    if not segs:
        print("face %d: no leaf intervals" % n)
        continue
    print("=" * 72)
    print("face %d: total turn along u %.1f deg over %.0f mm, %d MoI leaves"
          % (n, cum[-1], cum_len[-1], len(segs)))
    print("  leaf   u_lo    u_hi   turn(deg)  len(mm)  cum-turn-at-end")
    peaks = []
    for a, b in segs:
        ia = int(round((a - u0) / (u1 - u0) * N))
        ib = int(round((b - u0) / (u1 - u0) * N))
        ia, ib = max(0, min(N, ia)), max(0, min(N, ib))
        turn = cum[ib] - cum[ia]
        peaks.append(turn)
        print("   %5.3f  %5.3f   %8.2f  %8.1f   %8.2f"
              % (a, b, turn, cum_len[ib] - cum_len[ia], cum[ib]))
    peaks = np.array(peaks)
    print("  per-leaf turn: min %.2f  median %.2f  max %.2f" %
          (peaks.min(), np.median(peaks), peaks.max()))
