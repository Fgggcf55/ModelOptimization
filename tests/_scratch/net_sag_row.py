"""Is a one-band strip the criterion's own output, or our reshape's simplification?

    python tests/_scratch/net_sag_row.py [def] [face,face,...]

Section 145 left faces 15/31 at 1 x 3 while MoI paves 7 x 1 there, and the step that
did it is ``_redistribute``: it buys a 0.5 mm cell sag that is *our* target, not
MoI's.  What this probe asks is whether the missing band is something MoI could
produce at all.

``my_compute_net_constants`` (`0x1805c9830`) hands back two control-net sags and two
control-net turns, one per direction:

  * sag: every pole's distance to the line through the ends of its own row
    (``iwgu_LineClosestPoint`` at `:175-190` one direction, `:437-447` the other),
    accumulated as a squared maximum from 0.0 (`:112`/`:115`) and square-rooted at
    the exit (`:1341-1346`);
  * turn: the control polygon's turning, converted to degrees at the exit
    (`:1336-1341`).

``TestAgainstTolerances`` (`0x180541890`) picks the direction to split by comparing
those two sags (`:137-146`) and never picks one that reads zero.  A ruled
(degree-1) direction reads *exactly* zero: its control polygon is the chord.

So the table says, per strip face, sag and turn in each direction.  A direction at
0.000 / 0.0 is one MoI cannot split, which makes its single band structural.
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
WANT = ([int(x) for x in sys.argv[2].split(",")] if len(sys.argv) > 2
        else [11, 12, 13, 15, 16, 22, 31])


def net(geometry):
    pu, pv = geometry.NbUPoles(), geometry.NbVPoles()
    return np.array([[(np.array(geometry.Pole(i + 1, j + 1).Coord())
                       / geometry.Weight(i + 1, j + 1))
                      for j in range(pv)] for i in range(pu)])


def line_gap(p, a, b):
    """Distance from p to the infinite line through a and b."""
    d = b - a
    n = np.linalg.norm(d)
    if n < 1e-12:
        return float(np.linalg.norm(p - a))
    w = p - a
    return float(np.linalg.norm(w - (w @ d / (n * n)) * d))


def sag_of(polys):
    worst = 0.0
    for p in polys:
        if len(p) < 3:
            continue
        for q in p[1:-1]:
            worst = max(worst, line_gap(q, p[0], p[-1]))
    return worst


def turn_of(polys):
    worst = 0.0
    for p in polys:
        total = 0.0
        for i in range(len(p) - 2):
            a, b = p[i + 1] - p[i], p[i + 2] - p[i + 1]
            na, nb = np.linalg.norm(a), np.linalg.norm(b)
            if na < 1e-9 or nb < 1e-9:
                continue
            total += float(np.arccos(np.clip(a @ b / (na * nb), -1.0, 1.0)))
        worst = max(worst, np.degrees(total))
    return worst


doc, label = cad_source.read_definition(
    Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad") / ("%d.xbf" % IDENT))
faces, _ = C._faces(XCAFDoc_ShapeTool.GetShape_s(label), tolerant=True)

print("face  poles  du dv |  u: sag     turn  |  v: sag     turn")
for fi in WANT:
    surf, bounds, rev, loops, sides = faces[fi - 1]
    g = surf.Surface()
    if hasattr(g, "Surface"):
        g = g.Surface()
    poles = net(g)
    du, dv = int(g.UDegree()), int(g.VDegree())
    along_u = [poles[:, j, :] for j in range(poles.shape[1])]
    along_v = [poles[i, :, :] for i in range(poles.shape[0])]
    print("%4d  %dx%-3d %d  %d  | %8.3f %6.1f | %8.3f %6.1f"
          % (fi, poles.shape[0], poles.shape[1], du, dv,
             sag_of(along_u), turn_of(along_u),
             sag_of(along_v), turn_of(along_v)))
