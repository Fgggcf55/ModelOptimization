"""Which grid axes sit on a shared edge, and how many faces vote on it?

`FB_BREAKS` refuses to re-space an axis whose boundary edge is used by more than
one face side, because one edge carries one sample set (section 141).  That
refusal is what keeps faces 23/26/27/28 at 22 columns while the control-net
bisection would give MoI's 15 and 13.  This probe prints, for every grid axis,
the two edge keys, how many face sides use each, and MoI's own count.

    python tests/_scratch/key_owner.py [def]
"""
import sys

sys.path.insert(0, "tests")
sys.path.insert(0, "app")
from pathlib import Path

from forgebridge import cad_cells as C, cad_source
from OCP.XCAFDoc import XCAFDoc_ShapeTool

IDENT = int(sys.argv[1]) if len(sys.argv) > 1 else 9
STORE = Path("tests/runs/hull4/out/USSnathonjames01assem.glb.cad")
doc, label = cad_source.read_definition(STORE / ("%d.xbf" % IDENT))
shape = XCAFDoc_ShapeTool.GetShape_s(label)
faces, edges = C._faces(shape, tolerant=True)
counts, _ = C._grid_counts(faces, edges, (12.0, 0.0, 35.0), 480000, {})

sides_of_key = {}
users = {}
for fi, (_, _, _, loops, sides) in enumerate(faces):
    if sides:
        for side, entry in sides.items():
            for key, _ in entry["segs"]:
                sides_of_key[key] = sides_of_key.get(key, 0) + 1
                users.setdefault(key, []).append((fi + 1, side))
    else:
        for loop in loops or ():
            for key, _ in loop:
                sides_of_key[key] = sides_of_key.get(key, 0) + 1
                users.setdefault(key, []).append((fi + 1, None))


def describe(entry):
    if entry["pole"]:
        return "pole"
    keys = [k for k, _ in entry["segs"]]
    votes = [sides_of_key.get(k, 0) for k in keys]
    return "%dx n=%d keys=%s votes=%s%s" % (
        len(keys), entry["cells"], keys, votes,
        " single" if len(keys) == 1 and votes == [1] else "")


for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    print("face %2d  s2 u=%s  s3=%s   |   s0 v=%s  s1=%s"
          % (i + 1, describe(sides[2]), describe(sides[3]),
             describe(sides[0]), describe(sides[1])))

# A shared edge can still carry per-cell bisection if every face that uses it
# ends up with the *same* columns.  Two faces on one edge see it from their own
# parameter spaces, so the numbers are compared in space: each face's columns are
# evaluated on its surface at the edge's row and projected onto the edge curve.
print()
print("shared u edges: do the users agree on the projected columns?")
for i, (surf, bounds, rev, loops, sides) in enumerate(faces):
    if not sides:
        continue
    entry = sides[2]
    if entry["pole"] or len(entry["segs"]) != 1:
        continue
    key = entry["segs"][0][0]
    if sides_of_key.get(key, 0) < 2:
        continue
    curve, a, b = C._iso(surf, bounds, 0, 0.5)
    n = entry["cells"]
    net = C._control_net(surf)
    if net is None:
        continue
    geometry = surf.Surface().Surface()

    def turn(lo, hi, _g=geometry, _n=net, _l=bounds[2], _h=bounds[3]):
        got = C._clipped_net_angle(_g, lo, hi, _l, _h)
        if got is None:
            return C._column_net_angle(_n[0], _n[1], lo, hi, range(_n[0].shape[1]))
        return got

    cols = C._net_split(C._parameters(curve, n, a, b), net[0], net[1], 12.0, 2, turn)
    print("  key %3d face %2d  n=%2d -> %2d  users=%s"
          % (key, i + 1, n, len(cols) - 1, users.get(key)))
