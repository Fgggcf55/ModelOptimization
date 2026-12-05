"""Is the base cell count floor(L/125)+1, and how far do the coarse faces stray?

    python tests/_scratch/maxedge_fit.py [def] [face ...]

166 closes the write chain: IwSurfaceCache+0x418 = IwSurfaceTessDriver+0x30, copied
verbatim in IwTess::CreateFaceTessCache (0x180522bf0:46), never written again.  It
reaches IwSurface::FindTessellationSplits as param_5, whose branch A
(0x18046f11c:120, taken when 0 < param_5 && sag == 0 && angle == 0) cuts the iso
curve into  len/param_5 + 1  equal-arc pieces:

    n = floor(L / maxedge) + 1

So the *base* cell width is not free: it is L / floor(L/125)+1, i.e. 114..125 mm.
Subdivision then bisects within a base cell, which is why the deepest leaf can be
15 mm while the base stays 122 mm.

This probe measures, per face, the LONGEST RUN of equal spacing in arc length (the
base cell survives as the run of untouched cells), converts it to a count, and
compares with floor(L/125)+1.  Faces whose run count is far off are the ones the
k-d path owns (no 3-D boundary curve on the node -> SubdivideNodeFast, 0x18049d140:44).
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
WANT = [int(x) for x in sys.argv[2:]] or [11, 12, 13, 22, 26, 23, 21]
MAXEDGE = 125.0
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

N_SAMP = 12000


def uv_of(surf, p):
    pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]), surf.Surface().Surface())
    return pr.LowerDistanceParameters() if pr.NbPoints() else None


def dedupe(x, tol=1e-4):
    x = np.sort(np.asarray(x, float))
    x = x[np.isfinite(x)]
    if not len(x):
        return x
    keep = [x[0]]
    for q in x[1:]:
        if q - keep[-1] > tol:
            keep.append(q)
    return np.array(keep)


def longest_run(ss, rel=0.02):
    """Longest run of consecutive ds that agree within `rel`; returns (count, width)."""
    ds = np.diff(ss)
    if len(ds) < 2:
        return 0, 0.0
    best = (1, ds[0])
    i = 0
    while i < len(ds):
        j = i
        while j + 1 < len(ds) and abs(ds[j + 1] - ds[i]) <= rel * ds[i]:
            j += 1
        w = float(np.mean(ds[i:j + 1]))
        # the base cell is the COARSEST *repeated* spacing, not the longest run
        # -- a bisected patch repeats more often but is finer than the base --
        # and a single wide gap is not a repeat (face 13's lone 0.25 gap is not
        # a 4-cell base; its 0.1667 repeats four times and is a 6-cell one).
        if j > i and w > best[1] * (1.0 + rel):
            best = (j - i + 1, w)
        i = j + 1
    return best


rows = []
for n in WANT:
    surf, bounds, rev, loops, sides = faces[n - 1]
    g = surf.Surface().Surface()
    bb = g.Bounds()
    u0, u1, v0, v1 = bb[0], bb[1], bb[2], bb[3]
    vmid = 0.5 * (v0 + v1)
    us = np.linspace(u0, u1, N_SAMP + 1)
    P = np.array([[surf.Value(float(u), float(vmid)).X(), surf.Value(float(u), float(vmid)).Y(),
                   surf.Value(float(u), float(vmid)).Z()] for u in us])
    seg = np.linalg.norm(np.diff(P, axis=0), axis=1)
    L = float(seg.sum())

    uline = []
    for i in np.where(owner == n - 1)[0]:
        p = np.array([uv_of(surf, V[j]) for j in F[i]])
        if not np.all(np.isfinite(p)):
            continue
        for k in range(len(p)):
            a, b = p[k], p[(k + 1) % len(p)]
            if abs(a[1] - b[1]) > 10 * abs(a[0] - b[0]) and abs(a[1] - b[1]) > 0.3:
                uline.append(0.5 * (a[0] + b[0]))
    uu = dedupe(uline)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    ss = np.interp(uu, us, cum) / cum[-1] if len(uu) else np.zeros(0)

    cnt, width = longest_run(ss) if len(ss) > 1 else (0, 0.0)
    n_run = int(round(1.0 / width)) if width > 0 else 0
    n_pred = int(np.floor(L / MAXEDGE)) + 1
    rows.append((n, L, len(ss), n_run, width * L, n_pred, L / n_pred))
    print("face %2d  L %8.1f  %3d lines  run n=%3d  %.1f mm   pred n=%3d -> %.1f mm  %s"
          % (n, L, len(ss), n_run, width * L, n_pred, L / n_pred,
             "OK" if n_run == n_pred else "off x%.2f" % (n_run / n_pred if n_pred else 0)))

print("-" * 78)
hit = sum(1 for r in rows if r[3] == r[5])
print("%d/%d faces with run count == floor(L/125)+1" % (hit, len(rows)))
