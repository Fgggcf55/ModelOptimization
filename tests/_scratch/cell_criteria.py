"""Which criterion stopped the bisection in each of MoI's 15 cells?

    python tests/_scratch/cell_criteria.py [def] [face]

Section 126 established that MoI's in-face cells come from midpoint bisection, so
widths differ by powers of two and no grading rule exists.  That leaves one
question: with a single pair of tolerances, why is the narrow end 4x finer than
the middle?  The bisection test (`FUN_1801aabe8`) has two independent stops --
chord height and tangent angle -- and it stops each interval on whichever it hits
first.  If that is the whole story, every cell should sit just under one of the
two limits:

  * the flat middle cells should be chord-limited (sag near the chord tolerance);
  * the curved end cells should be angle-limited (turning near the angle tolerance).

So measure both per cell, on the face's mid-v isocurve.
"""
import sys
sys.path.insert(0, "tests")
sys.path.insert(0, "app")
import numpy as np
from pathlib import Path
from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.gp import gp_Pnt, gp_Vec

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
FACE = int(sys.argv[2]) if len(sys.argv) > 2 else 23
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
surf = faces[FACE - 1][0].Surface().Surface()

# the 15 cell boundaries, from 06 section 124.2 / 126.4
U = np.array([0.0, 0.0233, 0.0467, 0.0700, 0.0934, 0.1389, 0.1844, 0.2751,
              0.3665, 0.4577, 0.5482, 0.6385, 0.7289, 0.8193, 0.9096, 1.0])
VMID = 0.5


def ev(u, v=VMID):
    p = gp_Pnt()
    du = gp_Vec()
    dv = gp_Vec()
    surf.D1(u, v, p, du, dv)
    return np.array(p.Coord()), np.array(du.Coord()), np.array(dv.Coord())


print("face %d, v=%.2f, %d cells" % (FACE, VMID, len(U) - 1))
print("cell   u0      u1      len_mm   sag_mm   turn_deg   sag/len  ")
rows = []
for i in range(len(U) - 1):
    a, b = U[i], U[i + 1]
    pa, ta, _ = ev(a)
    pb, tb, _ = ev(b)
    L = float(np.linalg.norm(pb - pa))
    # worst distance from the true curve to the chord, 33 samples
    ts = np.linspace(a, b, 33)[1:-1]
    pts = np.array([ev(t)[0] for t in ts])
    d = pb - pa
    n = np.linalg.norm(d)
    rel = pts - pa
    along = np.clip(rel @ d / (n * n), 0.0, 1.0)
    sag = float(np.linalg.norm(rel - along[:, None] * d, axis=1).max())
    # turning: angle between the two end tangents (3D)
    cos = float(np.dot(ta, tb) / (np.linalg.norm(ta) * np.linalg.norm(tb)))
    turn = float(np.degrees(np.arccos(np.clip(cos, -1.0, 1.0))))
    rows.append((a, b, L, sag, turn))
    print("%2d  %.4f  %.4f  %7.1f  %7.2f  %8.3f   %.2e"
          % (i + 1, a, b, L, sag, turn, sag / max(L, 1e-9)))

rows = np.array(rows, dtype=float)
print("\nby tier (width in 43.87-unit grid terms)")
unit = 1.0 / 43.87
tiers = {}
for a, b, L, sag, turn in rows:
    k = int(round((b - a) / unit))
    tiers.setdefault(k, []).append((L, sag, turn))
for k in sorted(tiers):
    arr = np.array(tiers[k])
    print("  width %d unit: n=%2d  len %7.1f mm  sag %7.2f mm  turn %6.2f deg"
          % (k, len(arr), arr[:, 0].mean(), arr[:, 1].mean(), arr[:, 2].mean()))

print("\nnormalised: sag / max(sag) and turn / max(turn), per cell")
for i, (a, b, L, sag, turn) in enumerate(rows):
    print("  %2d  u %.3f-%.3f  sag %6.2f (%4.1f%%)  turn %6.2f (%4.1f%%)"
          % (i + 1, a, b, sag, 100 * sag / rows[:, 3].max(),
             turn, 100 * turn / rows[:, 4].max()))

# Fourth criterion of FUN_1801aabe8: |T| * dt / chord must stay inside [0.5, 2].
# It is a pure parameterisation test -- it fires on straight, uniform-curvature
# intervals whose speed varies.  Report it per cell.
print("\nspeed ratio  |T|*du/chord  (0.5..2 accepted, outside -> split)")
for i in range(len(U) - 1):
    a, b = U[i], U[i + 1]
    pa, ta, _ = ev(a)
    pb, tb, _ = ev(b)
    du = b - a
    chord = float(np.linalg.norm(pb - pa))
    ra = float(np.linalg.norm(ta)) * du / chord
    rb = float(np.linalg.norm(tb)) * du / chord
    # and the same ratio per half cell, to see how fast it moves
    m = 0.5 * (a + b)
    pm, tm, _ = ev(m)
    r1 = float(np.linalg.norm(ta)) * (m - a) / max(np.linalg.norm(pm - pa), 1e-9)
    r2 = float(np.linalg.norm(tm)) * (b - m) / max(np.linalg.norm(pb - pm), 1e-9)
    flag = "SPLIT" if (ra < 0.5 or ra > 2 or rb < 0.5 or rb > 2) else ""
    print("  %2d  u %.4f-%.4f   start %.3f  end %.3f   halves %.3f / %.3f  %s"
          % (i + 1, a, b, ra, rb, r1, r2, flag))
