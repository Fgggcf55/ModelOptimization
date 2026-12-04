"""Where does a grid face's count come from?  Settle -> coarsen -> redistribute.

    python tests/_scratch/strip_ledger.py [def] [angle]

Section 142.7 left one number on the strips: our base is 8 columns where MoI paves
9 (faces 11/16), and 1x3 where MoI paves 7x1 (15/31).  The queue asked whether the
missing cell is lost to the p90 aggregation (section 113) or to ``_sag_floor``'s
narrow-edge mask (section 103).

Neither: the count is decided in three stages, and this probe prints all three for
every grid face by re-running ``_grid_counts`` with the stages switched off.

  settle        the angle rule (row = mean, local = peak, geometric mean, sag floor)
  + coarsen     ``_coarsen`` walks each direction back by halves while the cell's
                sag stays under half of ``_SAG_MM``
  + redistribute ``_redistribute`` re-shapes the grid to reach ``FB_REDIST_MM``

The last column is MoI's own column/row count on that face, read from the oracle.

It also sweeps the cell sag against the count for the three strip faces, and asks
which absolute limit, under which staircase, would reproduce MoI's counts.  A
limit that gives 9 on face 11 and 8 on its twin 12 is the only one that counts:
the two faces differ by 15% in length and MoI paves them one cell apart.
"""
import json
import os
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
ANGLE = float(sys.argv[2]) if len(sys.argv) > 2 else 12.0
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)


def cells_of(**flags):
    """One full ``_grid_counts`` pass with stages switched off by environment."""
    saved = {k: os.environ.get(k) for k in flags}
    os.environ.update({k: v for k, v in flags.items() if v is not None})
    try:
        counts, _ = C._grid_counts(faces, edges, (ANGLE, 0.0, 35.0), 480000, {})
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    out = {}
    for i, (_, _, _, _, sides) in enumerate(faces):
        if sides:
            out[i + 1] = (sides[2]["cells"], sides[0]["cells"])
    return out


full = cells_of()
settle = cells_of(FB_NO_COARSEN="1")          # also disables redistribute
coarse = cells_of(FB_NO_REDIST="1")

# --- MoI's own columns per face ---------------------------------------------
V, F = [], []
for line in open("D:/moi_capture/_oracle/hull4_moi.obj", encoding="utf-8", errors="ignore"):
    if line.startswith("v "):
        V.append([float(x) for x in line.split()[1:4]])
    elif line.startswith("f "):
        F.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
V = np.array(V)
V = np.stack([V[:, 0], -V[:, 2], V[:, 1]], axis=1)
owner = np.array(json.loads(
    Path("tests/_scratch/_out/moi_owner.json").read_text())["owner"])


def moi_grid(surf, idx):
    """Rows and cells of MoI's polygons on one face, read in its uv frame.

    The cell count is the *polygon* count, not "how many distinct u values a row
    carries": MoI's rectangles absorb the boundary curve's own sample points as
    extra collinear vertices on their edges (faces 13/14 carry 17 and 21 distinct
    u on a single row while tiling it with 6 and 7 polygons).  The old reading
    counted those samples and reported 11/12/9/10 columns for faces whose cells
    are 6/7/6/7 -- see section 147.
    """
    pts = np.unique(np.round(np.concatenate([V[F[i]] for i in idx]), 6), axis=0)
    uv = []
    for p in pts:
        pr = GeomAPI_ProjectPointOnSurf(gp_Pnt(*[float(x) for x in p]),
                                       surf.Surface().Surface())
        if pr.NbPoints():
            uv.append(pr.LowerDistanceParameters())
    uv = np.array(uv)
    rows = np.unique(np.round(uv[:, 1], 4))
    # distinct u per row: the *sample* count, kept only to show the difference
    samples = 0
    for r in rows:
        sel = np.abs(np.round(uv[:, 1], 4) - r) < 1e-9
        samples = max(samples, len(np.unique(np.round(uv[sel, 0], 4))))
    return len(idx) + 1, len(rows), samples


print("%4s %8s %8s %8s %8s   %s"
      % ("face", "settle", "coarsen", "redist", "final", "MoI cells x rows (row samples)"))
ledger = {}
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    n = i + 1
    idx = np.where(owner == i)[0]
    mg = moi_grid(surf, idx) if len(idx) else (0, 0, 0)
    print("%4d %8s %8s %8s %8s   %dx%d (%d)"
          % (n, "%dx%d" % settle[n], "%dx%d" % coarse[n], "%dx%d" % full[n],
             "%dx%d" % full[n], mg[0] - 1 if mg[0] else 0, mg[1] - 1 if mg[1] else 0,
             mg[2]))
    ledger[n] = (settle[n], coarse[n], full[n], mg)

# --- the sag staircase on the three strips ----------------------------------
print()
print("cell sag (mm) against the column count, and which count a limit picks")
print("%4s %5s %8s %8s %8s %8s %8s"
      % ("face", "n", "sag", "tilt", "halving", "-1 step", "MoI"))
MOI = {11: 9, 12: 8, 15: 7}
for n in (11, 12, 15):
    surf, bounds, rev, loops, sides = faces[n - 1]
    if not sides:
        continue
    rows = max(1, sides[0]["cells"])
    start = settle[n][0]
    sag = {}
    for k in range(1, max(start, 16) + 1):
        try:
            s, t = C._cell_measure(surf, bounds, rev, k, rows)
        except (C.UnsupportedSurface, ZeroDivisionError, ValueError):
            continue
        sag[k] = (s, t)
    base = sag[start][1] if start in sag else 0.0

    def pick(limit, step):
        """The count ``_coarsen`` lands on: sag under ``limit`` and tilt in budget."""
        k2 = start
        while k2 > 1:
            trial = k2 - k2 // 2 if step == "half" else k2 - 1
            if trial not in sag or sag[trial][0] > limit:
                break
            if sag[trial][1] > max(ANGLE, base):
                break
            k2 = trial
        return k2

    for k in sorted(sag):
        if k not in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 16, 20, 24, 32):
            continue
        s, t = sag[k]
        print("%4d %5d %8.3f %8.1f %8d %8d %8d"
              % (n, k, s, t, pick(3.0, "half"), pick(3.0, "one"), MOI[n]))
    print()
    for limit in (1.0, 1.5, 1.8, 2.0, 2.5, 3.0, 4.0):
        print("   limit %.1f: halving %d   -1 step %d   (MoI %d)"
              % (limit, pick(limit, "half"), pick(limit, "one"), MOI[n]))
    print()

print("int(L/125+1) against MoI's columns:")
for n in (11, 12, 15, 22, 23, 26):
    surf, bounds, rev, loops, sides = faces[n - 1]
    if not sides:
        continue
    curve, a, b = C._iso(surf, bounds, 0, 0.5)
    ts = np.linspace(a, b, 801)
    p = np.array([list(curve.Value(float(t)).Coord()) for t in ts])
    L = float(np.linalg.norm(np.diff(p, axis=0), axis=1).sum())
    print("  face %2d  L %8.1f  int(L/125+1) %3d  MoI %3d"
          % (n, L, int(L / 125.0 + 1), ledger[n][3][0] - 1 if ledger[n][3][0] else 0))
